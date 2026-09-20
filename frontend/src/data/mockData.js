/* =========================================================
   DASHBOARD KPI DATA
========================================================= */

export const dashboardStats = {
  documentsProcessed: 0,
  fieldsFlagged: 0,
  mismatchesCaught: 0,
  avgConfidence: 0,
};

/* =========================================================
   TRANSACTIONS
========================================================= */

export const transactions = [

  /* =======================================================
     TRANSACTION TXN-1042
  ======================================================= */

  {
    id: "TXN-1042",

    label: "Transaction TXN-1042",

    mismatchCount: 2,

    status: "needs_review",

    documents: [

      {
        document_id: "DOC-001",

        type: "purchase_order",

        name: "Purchase order",

        status: "Uploaded",

        fileName: "PO-8821.pdf",

        fileType: "pdf",
      },

      {
        document_id: "DOC-002",

        type: "invoice",

        name: "Supplier invoice",

        status: "Uploaded",

        fileName: "INV-2026-0451.pdf",

        fileType: "pdf",
      },

      {
        document_id: "DOC-003",

        type: "eway_bill",

        name: "E-way bill",

        status: "Uploaded",

        fileName: "EWB-55102.pdf",

        fileType: "pdf",
      },

      {
        document_id: "DOC-004",

        type: "grn",

        name: "GRN",

        status: "Uploaded",

        fileName: "GRN-4017.pdf",

        fileType: "pdf",
      },

      {
        document_id: null,

        type: "weighbridge",

        name: "Weighbridge",

        status: "Not uploaded",

        fileName: null,

        fileType: null,
      },
    ],

    validations: [

      {
        id: "validation-1",

        title:
          "E-way bill and GRN — vehicle number",

        detail:
          "MH12AB1034 matches on both documents",

        status: "Match",
      },

      {
        id: "validation-2",

        title:
          "Supplier bill and E-way bill — invoice number",

        detail:
          "INV-2026-0451 matches on both documents",

        status: "Match",
      },

      {
        id: "validation-3",

        title:
          "Supplier bill and GRN — quantity",

        detail:
          "Invoice 500 kg vs GRN 460 kg — 40 kg off (8%, tolerance 5%)",

        status: "Mismatch",
      },

      {
        id: "validation-4",

        title:
          "Weighbridge receipt and GRN — weight",

        detail:
          "Waiting on weighbridge receipt upload",

        status: "Pending",
      },
    ],
  },


  /* =======================================================
     TRANSACTION TXN-1043
  ======================================================= */

  {
    id: "TXN-1043",

    label: "Transaction TXN-1043",

    mismatchCount: 0,

    status: "processed",

    documents: [

      {
        document_id: "DOC-101",

        type: "purchase_order",

        name: "Purchase order",

        status: "Uploaded",

        fileName: "PO-8822.pdf",

        fileType: "pdf",
      },

      {
        document_id: "DOC-102",

        type: "invoice",

        name: "Supplier invoice",

        status: "Uploaded",

        fileName: "INV-2026-0452.pdf",

        fileType: "pdf",
      },

      {
        document_id: "DOC-103",

        type: "eway_bill",

        name: "E-way bill",

        status: "Uploaded",

        fileName: "EWB-55103.pdf",

        fileType: "pdf",
      },

      {
        document_id: "DOC-104",

        type: "grn",

        name: "GRN",

        status: "Uploaded",

        fileName: "GRN-4018.pdf",

        fileType: "pdf",
      },

      {
        document_id: "DOC-105",

        type: "weighbridge",

        name: "Weighbridge",

        status: "Uploaded",

        fileName: "WB-7812.pdf",

        fileType: "pdf",
      },
    ],

    validations: [

      {
        id: "validation-5",

        title:
          "Supplier bill and E-way bill — invoice number",

        detail:
          "INV-2026-0452 matches on both documents",

        status: "Match",
      },

      {
        id: "validation-6",

        title:
          "E-way bill and GRN — vehicle number",

        detail:
          "MH14CD2045 matches on both documents",

        status: "Match",
      },

      {
        id: "validation-7",

        title:
          "Supplier bill and GRN — quantity",

        detail:
          "300 kg matches 300 kg",

        status: "Match",
      },
    ],
  },
];