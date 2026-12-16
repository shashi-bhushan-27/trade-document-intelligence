import { useState } from "react";
import {
  FileText,
  CheckCircle2,
  AlertCircle,
  Loader2,
} from "lucide-react";

import { documentLabel } from "../utils/review";


/*
  One card per document type. An uploaded document's card opens it for
  review (with "Replace file" to upload a new version); a missing
  one's card uploads it. While a type is uploading, its card shows a
  spinner and can't be clicked.
*/
export default function DocumentsPanel({
  documents = [],
  selectedDocumentId = null,
  uploadingTypes = new Set(),
  uploadStatusByType = {},
  onSelect,
  onUpload,
  onReplace,
}) {
  const [replacementTarget, setReplacementTarget] = useState(null);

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

            const uploadState = uploadStatusByType[type] || {};
            const stage = uploadState.stage;

            const busy = uploadingTypes.has(type);
            const isUploading =
              busy && (stage === "uploading" || !stage);
            const isProcessing =
              busy && stage === "processing";
            const failed = stage === "failed";
            const completed = stage === "completed";

            const progress = Number.isFinite(uploadState.progress)
              ? Math.max(0, Math.min(100, uploadState.progress))
              : null;

            const cardClass = [
              "document-card",
              selected && "selected",
              busy && "uploading",
            ].filter(Boolean).join(" ");


            return (
              <div
                key={
                  document.document_id ||
                  document.id ||
                  type
                }
                className={cardClass}
                aria-busy={busy}
              >

              <button
                type="button"
                className="document-card-main"
                disabled={busy}
                aria-pressed={
                  reviewable
                    ? selected
                    : undefined
                }
                title={
                  busy
                    ? "Uploading and reading this document..."
                    : reviewable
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
                    failed
                      ? "document-status failed"
                      : isUploading || isProcessing
                        ? "document-status processing"
                        : uploaded || completed
                          ? "document-status uploaded"
                          : "document-status not-uploaded"
                  }
                  role={busy || failed ? "status" : undefined}
                  aria-live="polite"
                >
                  {failed ? (
                    <>
                      <AlertCircle size={13} />
                      Upload failed
                    </>
                  ) : isUploading ? (
                    <>
                      <Loader2 size={13} className="spin" />
                      {progress !== null
                        ? `Uploading ${progress}%`
                        : "Uploading..."}
                    </>
                  ) : isProcessing ? (
                    <>
                      <Loader2 size={13} className="spin" />
                      Processing OCR...
                    </>
                  ) : uploaded || completed ? (
                    <>
                      <CheckCircle2 size={13} />
                      Uploaded
                    </>
                  ) : (
                    <>
                      <AlertCircle size={13} />
                      Not uploaded
                    </>
                  )}
                </div>

                {isUploading && progress !== null && (
                  <div
                    className="document-upload-progress"
                    role="progressbar"
                    aria-label="File upload progress"
                    aria-valuemin={0}
                    aria-valuemax={100}
                    aria-valuenow={progress}
                  >
                    <div
                      className="document-upload-progress-fill"
                      style={{ width: `${progress}%` }}
                    />
                  </div>
                )}
{document.fileName && (
                  <div className="document-file">
                    {
                      document.fileName
                    }
                  </div>
                )}

              </button>

              {failed && uploadState.error && (
                <div className="document-upload-error" role="alert">
                  {uploadState.error}
                </div>
              )}

              {reviewable && !busy && (
                <button
                  type="button"
                  className="document-card-replace"
                  onClick={() => setReplacementTarget({ type, name, fileName: document.fileName || "Current uploaded file" })}
                >
                  {failed ? "Retry upload" : "Replace file"}
                </button>
              )}

              </div>
            );
          }
        )}

      </div>


      {replacementTarget && (
        <div
          className="replacement-dialog-backdrop"
          onClick={(event) => {
            if (event.target === event.currentTarget) {
              setReplacementTarget(null);
            }
          }}
        >
          <section
            className="replacement-dialog"
            role="alertdialog"
            aria-modal="true"
            aria-labelledby="replacement-dialog-title"
            aria-describedby="replacement-dialog-description"
          >
            <div className="replacement-dialog-icon">
              <FileText size={23} />
            </div>

            <h3 id="replacement-dialog-title">
              {uploadStatusByType[replacementTarget.type]?.stage === "failed"
                ? "Retry document upload?"
                : `Replace ${replacementTarget.name}?`}
            </h3>

            <p className="replacement-dialog-current">
              Current file: <strong>{replacementTarget.fileName}</strong>
            </p>

            <p
              id="replacement-dialog-description"
              className="replacement-dialog-description"
            >
              A new file will replace the existing document in this transaction.
              The new document will go through OCR and extraction again.
            </p>

            <div className="replacement-dialog-actions">
              <button
                type="button"
                className="replacement-dialog-cancel"
                onClick={() => setReplacementTarget(null)}
              >
                Cancel
              </button>

              <button
                type="button"
                className="replacement-dialog-confirm"
                onClick={() => {
                  const documentType = replacementTarget.type;
                  setReplacementTarget(null);
                  onReplace(documentType);
                }}
              >
                Confirm replacement
              </button>
            </div>
          </section>
        </div>
      )}
    </section>
  );
}