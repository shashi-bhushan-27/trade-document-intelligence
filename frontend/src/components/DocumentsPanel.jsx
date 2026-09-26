import {
  FileText,
  CheckCircle2,
  AlertCircle,
} from "lucide-react";

import { documentLabel } from "../utils/review";


/*
  One card per document type. An uploaded document's card opens it for
  review (with "Replace file" to upload a new version); a missing
  one's card uploads it.
*/
export default function DocumentsPanel({
  documents = [],
  selectedDocumentId = null,
  onSelect,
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
              documentLabel(type) ||
              document.name ||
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


            const reviewable =
              Boolean(
                document.document_id
              );

            const selected =
              reviewable &&
              document.document_id ===
                selectedDocumentId;


            return (
              <div
                key={
                  document.document_id ||
                  document.id ||
                  type
                }
                className={
                  selected
                    ? "document-card selected"
                    : "document-card"
                }
              >

              <button
                type="button"
                className="document-card-main"
                aria-pressed={
                  reviewable
                    ? selected
                    : undefined
                }
                title={
                  reviewable
                    ? "Open for review"
                    : "Upload this document"
                }
                onClick={() =>
                  reviewable
                    ? onSelect(document.document_id)
                    : onUpload(type)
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

              {reviewable && (
                <button
                  type="button"
                  className="document-card-replace"
                  onClick={() =>
                    onUpload(type)
                  }
                >
                  Replace file
                </button>
              )}

              </div>
            );
          }
        )}

      </div>

    </section>
  );
}