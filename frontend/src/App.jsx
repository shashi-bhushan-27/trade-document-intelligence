import {
  useEffect,
  useRef,
  useState,
} from "react";

import "./App.css";

import Header from "./components/Header";
import MobileNavigation from "./components/MobileNavigation";
import StatsBar from "./components/StatsBar";
import TransactionSelector from "./components/TransactionSelector";
import DocumentsPanel from "./components/DocumentsPanel";
import ExtractedFields from "./components/ExtractedFields";
import PrintedFields from "./components/PrintedFields";
import LineItems from "./components/LineItems";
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
  saveLineItem,
  USE_MOCK_API,
} from "./services/api";

import {
  LINE_ITEM_COLUMNS,
  changedLineItemColumns,
  documentLabel,
  fieldNeedsReview,
  formatFieldLabel,
} from "./utils/review";


/* =========================================================
   HELPERS
========================================================= */

/*
  The raw value as the reviewer edits and saves it. Unit and
  currency are shown beside the input rather than baked into
  the text, so a saved correction stays machine-readable.
*/
function editableValue(
  value
) {
  return value === null ||
    value === undefined
    ? ""
    : String(value);
}


/*
  What OCR actually read for a value, sliced from the document's
  OCR text by the span the backend located - e.g. "33,32,385.00"
  for an amount stored as 3332385.
*/
function ocrReadFor(
  fieldOcr,
  ocrText,
  charConfidences
) {
  const span =
    fieldOcr?.span;

  if (!fieldOcr || !span) {
    return null;
  }

  return {
    text: ocrText.slice(span[0], span[1]),
    charConfidences: charConfidences
      ? charConfidences.slice(span[0], span[1])
      : null,
    confidence: fieldOcr.confidence,
    minCharConfidence: fieldOcr.min_char_confidence,
  };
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
        editableValue(
          field.value
        );


      const needsReview =
        fieldNeedsReview(field);


      const ocrRead =
        ocrReadFor(
          field.ocr,
          ocrText,
          charConfidences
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


/*
  Every other label/value printed on the document, in its own
  sections and reading order. field_name is "printed.{n}", which
  POST /corrections accepts like any key field.
*/
function normalizePrintedFields(
  document
) {
  const ocrText =
    document?.ocr?.raw_text || "";

  const charConfidences =
    document?.ocr?.char_confidences || null;

  return (
    document?.printed_fields || []
  ).map((field) => {
    const value =
      editableValue(field.value);

    return {
      key: field.field_name,
      section: field.section || null,
      label: field.label || "",
      value,
      originalValue: value,
      confidence: Number(field.confidence ?? 0),
      ocrRead: ocrReadFor(field.ocr, ocrText, charConfidences),
    };
  });
}


function normalizeLineItems(
  document
) {
  const ocrText =
    document?.ocr?.raw_text || "";

  const charConfidences =
    document?.ocr?.char_confidences || null;

  return (
    document?.line_items || []
  ).map((item) => {
    const cells =
      Object.fromEntries(
        LINE_ITEM_COLUMNS.map((column) => [
          column.key,
          editableValue(item[column.key]),
        ])
      );

    return {
      position: item.position,
      cells,
      originalCells: cells,
      confidence: Number(item.confidence ?? 0),
      // How clearly the item's name was read.
      ocrRead: ocrReadFor(item.ocr, ocrText, charConfidences),
    };
  });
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
      documentLabel(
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

    printedFields:
      normalizePrintedFields(
        document
      ),

    lineItems:
      normalizeLineItems(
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

  // Shared appearance preference
  const [theme, setTheme] = useState(() => {
    try {
      return window.localStorage.getItem("trade-doc-theme") === "dark"
        ? "dark"
        : "light";
    } catch {
      return "light";
    }
  });

  useEffect(() => {
    try {
      window.localStorage.setItem("trade-doc-theme", theme);
    } catch {
      // The application remains usable if browser storage is unavailable.
    }
  }, [theme]);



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

  /*
    Document types being uploaded and processed right now: their
    cards show a spinner and can't be clicked until it's done.
  */
  const [
    uploadingTypes,
    setUploadingTypes,
  ] = useState(() => new Set());

  const uploading =
    uploadingTypes.size > 0;

  function markUploading(
    documentType,
    active
  ) {
    setUploadingTypes((current) => {
      const next = new Set(current);

      if (active) {
        next.add(documentType);
      } else {
        next.delete(documentType);
      }

      return next;
    });
  }


  // Per-document upload and OCR progress.
  const [
    uploadStatusByType,
    setUploadStatusByType,
  ] = useState({});

  function updateUploadStatus(documentType, updates) {
    setUploadStatusByType((current) => ({
      ...current,
      [documentType]: {
        ...(current[documentType] || {}),
        ...updates,
      },
    }));
  }

  const [mobileSourcePickerRequest, setMobileSourcePickerRequest] = useState(null);

  const fileInputRef =
    useRef(null);

  const cameraInputRef =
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


      // Uploaded ones only: the "Not uploaded" placeholder card for
      // an invoice would otherwise win and leave nothing selected.
      const invoiceDocument =
        current.documents?.find(
          (document) =>
            document.document_id &&
            (document.type ===
              "invoice" ||
              document.type ===
                "supplier_invoice")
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


  function updatePrintedField(
    key,
    value
  ) {
    setSelectedDocument((current) =>
      current
        ? {
            ...current,
            printedFields: current.printedFields.map((field) =>
              field.key === key ? { ...field, value } : field
            ),
          }
        : current
    );
  }


  function updateLineItem(
    position,
    changes
  ) {
    setSelectedDocument((current) =>
      current
        ? {
            ...current,
            lineItems: current.lineItems.map((item) =>
              item.position === position
                ? { ...item, cells: { ...item.cells, ...changes } }
                : item
            ),
          }
        : current
    );
  }


  function discardChanges() {
    setSelectedDocument((current) =>
      current
        ? {
            ...current,
            fields: current.fields.map((field) => ({
              ...field,
              value: field.originalValue,
            })),
            printedFields: current.printedFields.map((field) => ({
              ...field,
              value: field.originalValue,
            })),
            lineItems: current.lineItems.map((item) => ({
              ...item,
              cells: item.originalCells,
            })),
          }
        : current
    );
  }


  /* =========================================================
     PENDING CHANGES

     Everything the reviewer has edited on this document - key
     fields, printed fields, item cells - is saved in one go.
     With no edits, saving confirms the first flagged key field
     as correct (its value is kept, confidence goes to 100%).
  ========================================================= */

  const isEdited =
    (field) =>
      field.value !==
      field.originalValue;


  const editedFields =
    selectedDocument?.fields?.filter(isEdited) || [];


  const editedPrintedFields =
    selectedDocument?.printedFields?.filter(isEdited) || [];


  const editedLineItems =
    selectedDocument?.lineItems?.filter(
      (item) => changedLineItemColumns(item).length > 0
    ) || [];


  const pendingChanges = [
    ...editedFields.map((field) => ({
      id: field.key,
      label: field.label,
      original: field.originalValue,
      current: field.value,
    })),

    ...editedPrintedFields.map((field) => ({
      id: field.key,
      label: field.section
        ? `${field.section} · ${field.label}`
        : field.label,
      original: field.originalValue,
      current: field.value,
    })),

    ...editedLineItems.flatMap((item) =>
      changedLineItemColumns(item).map((key) => ({
        id: `line_item.${item.position}.${key}`,
        label: `Item ${item.position + 1} · ${
          LINE_ITEM_COLUMNS.find((column) => column.key === key).label
        }`,
        original: item.originalCells[key],
        current: item.cells[key],
      }))
    ),
  ];


  const reviewField =
    selectedDocument
      ?.fields
      ?.find(
        fieldNeedsReview
      );


  /* =========================================================
     SAVE CORRECTIONS
  ========================================================= */

  async function handleSaveCorrection() {

    const confirmOnly =
      pendingChanges.length === 0;

    if (confirmOnly && !reviewField) {
      return;
    }

    const fieldsToSave =
      confirmOnly
        ? [reviewField]
        : editedFields;

    const savedKeys =
      new Set(
        [
          ...fieldsToSave,
          ...editedPrintedFields,
        ].map(
          (field) => field.key
        )
      );

    const savedPositions =
      new Set(
        editedLineItems.map(
          (item) => item.position
        )
      );


    setSavingCorrection(
      true
    );


    const transactionId =
      selectedTransaction?.id ||
      selectedDocument
        ?.transaction_id;

    const documentId =
      selectedDocument
        ?.document_id;

    try {

      for (const field of [...fieldsToSave, ...editedPrintedFields]) {

        await saveCorrection({

          transactionId,

          documentId,

          fieldKey:
            field.key,

          originalValue:
            field.originalValue,

          correctedValue:
            field.value,
        });
      }


      for (const item of editedLineItems) {

        await saveLineItem(
          documentId,
          item.position,
          Object.fromEntries(
            changedLineItemColumns(item).map((key) => [
              key,
              item.cells[key],
            ])
          )
        );
      }


      const markSaved =
        (field) =>
          savedKeys.has(field.key)
            ? {
                ...field,
                confidence: 1,
                needsReview: false,
                status: "Accepted",
                originalValue: field.value,
              }
            : field;


      setSelectedDocument(
        (current) => {

          if (!current) {
            return current;
          }

          return {
            ...current,

            fields:
              current.fields.map(markSaved),

            printedFields:
              current.printedFields.map(markSaved),

            lineItems:
              current.lineItems.map((item) =>
                savedPositions.has(item.position)
                  ? {
                      ...item,
                      confidence: 1,
                      originalCells: item.cells,
                    }
                  : item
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

  function requestReplacementUpload(documentType) {
    const isMobile =
      typeof window.matchMedia === "function"
        ? window.matchMedia("(max-width: 750px)").matches
        : window.innerWidth <= 750;

    if (isMobile) {
      setMobileSourcePickerRequest({
        documentType,
        requestId: Date.now(),
      });
      return;
    }

    openFilePicker(documentType, "files");
  }


  function openFilePicker(
    documentType = "invoice",
    source = "files"
  ) {

    if (uploadingTypes.has(documentType)) {
      window.alert(
        `${documentLabel(documentType)} is still uploading. Wait for it to finish.`
      );
      return;
    }

    setPendingDocumentType(documentType);

    const inputRef =
      source === "camera"
        ? cameraInputRef
        : fileInputRef;

    if (inputRef.current) {
      inputRef.current.value = "";
      inputRef.current.click();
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


    markUploading(documentType, true);

    updateUploadStatus(documentType, {
      stage: "uploading",
      progress: 0,
      fileName: file.name,
      error: null,
    });


    try {

      /* =========================================
         1. POST /documents/upload
      ========================================= */

      const uploadResult = await uploadDocument(
        file,
        transactionId,
        documentType,
        documentId,
        (percentage) => {
          updateUploadStatus(documentType, {
            stage: "uploading",
            progress: percentage,
          });
        }
      );

      updateUploadStatus(documentType, {
        stage: "processing",
        progress: null,
      });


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

      if (String(processed?.status || "").toLowerCase() === "failed") {
        throw new Error(
          "OCR/extraction failed for this document. Check the backend log, then retry."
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


      updateUploadStatus(documentType, {
        stage: "completed",
        progress: 100,
        error: null,
      });

      console.log(
        "Upload and backend processing completed successfully."
      );

    } catch (error) {

      updateUploadStatus(documentType, {
        stage: "failed",
        progress: null,
        error: error.message || "Document upload failed.",
      });

      console.error(
        "Document upload failed:",
        error
      );


      alert(
        error.message ||
          "Document upload failed."
      );

    } finally {

      markUploading(
        documentType,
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
    <div className="app" data-theme={theme}>

      {/* Direct file picker */}

      {/* PDF and image selection */}
      <input
        ref={fileInputRef}
        type="file"
        accept=".pdf,.png,.jpg,.jpeg"
        className="hidden-file-input"
        onChange={handleFileSelected}
      />

      {/* Rear camera capture on supported mobile browsers */}
      <input
        ref={cameraInputRef}
        type="file"
        accept="image/jpeg,image/png"
        capture="environment"
        className="hidden-file-input"
        onChange={handleFileSelected}
      />


      {/* Header */}

      {USE_MOCK_API && (
        <div className="demo-banner" role="status">
          Demo mode: showing sample data, not your documents. Uploads are
          not saved. Set VITE_USE_MOCK_API=false in frontend/.env to use
          the real backend.
        </div>
      )}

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

              selectedDocumentId={
                selectedDocument
                  ?.document_id
              }

              uploadingTypes={
                uploadingTypes
              }

              uploadStatusByType={uploadStatusByType}

              onSelect={
                loadDocument
              }

              onUpload={
                openFilePicker
              }

              onReplace={requestReplacementUpload}

            />


            {/* EXTRACTED FIELDS + ORIGINAL DOCUMENT */}

            <div className="review-columns">

              <div className="review-extracted">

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

                  documentName={
                    selectedDocument
                      ?.name
                  }

                />

                {selectedDocument && (
                  <>
                    <LineItems
                      items={
                        selectedDocument.lineItems
                      }
                      onItemChange={
                        updateLineItem
                      }
                    />

                    <PrintedFields
                      fields={
                        selectedDocument.printedFields
                      }
                      onFieldChange={
                        updatePrintedField
                      }
                    />
                  </>
                )}

                {/* In this column, so the original stays in view
                    down to the save button. */}
                <ReviewerCorrection

                  pendingChanges={
                    pendingChanges
                  }

                  field={
                    reviewField
                  }

                  onSave={
                    handleSaveCorrection
                  }

                  onDiscard={
                    discardChanges
                  }

                  saving={
                    savingCorrection
                  }

                />

              </div>

              {/* Stays in view while the extracted side scrolls, so
                  every value can be checked against the original. */}
              <div className="review-original">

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

          <SettingsPanel theme={theme} onThemeChange={setTheme} />

        )}

      </main>

      <MobileNavigation
        activeTab={activeTab}
        setActiveTab={setActiveTab}
        onUpload={openFilePicker}
        uploading={uploading}
        sourcePickerRequest={mobileSourcePickerRequest}
      />
</div>
  );
}


export default App;