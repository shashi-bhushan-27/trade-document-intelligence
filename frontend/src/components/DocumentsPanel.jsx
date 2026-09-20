import {
  FileText,
  CheckCircle2,
  AlertCircle,
} from "lucide-react";

const documentLabels = {
  purchase_order:
    "Purchase order",

  supplier_invoice:
    "Supplier invoice",

  invoice:
    "Supplier invoice",

  eway_bill:
    "E-way bill",

  grn:
    "GRN",

  weighbridge:
    "Weighbridge",
};


export default function DocumentsPanel({
  documents = [],
  onUpload,
}) {
  return (
    <section className="panel">

      <div className="section-title">
        Documents in this transaction
      </div>


      <div className="documents-grid">

        {documents.map(
          (document, index) => {

            const type =
              document.type ||
              document.document_type ||
              `document-${index}`;

            const name =
              document.name ||
              documentLabels[type] ||
              "Document";

            const uploaded =
              document.status ===
                "Uploaded" ||
              document.status ===
                "uploaded" ||
              document.status ===
                "processed" ||
              Boolean(
                document.fileName
              );


            return (
              <button
                key={
                  document.document_id ||
                  document.id ||
                  type
                }
                type="button"
                className="document-card"
                onClick={() =>
                  onUpload(type)
                }
              >

                <div className="document-icon">
                  <FileText
                    size={22}
                  />
                </div>


                <div className="document-name">
                  {name}
                </div>


                <div
                  className={
                    uploaded
                      ? "document-status uploaded"
                      : "document-status not-uploaded"
                  }
                >

                  {uploaded ? (
                    <>
                      <CheckCircle2
                        size={13}
                      />
                      Uploaded
                    </>
                  ) : (
                    <>
                      <AlertCircle
                        size={13}
                      />
                      Not uploaded
                    </>
                  )}

                </div>


                {document.fileName && (
                  <div className="document-file">
                    {
                      document.fileName
                    }
                  </div>
                )}

              </button>
            );
          }
        )}

      </div>

    </section>
  );
}