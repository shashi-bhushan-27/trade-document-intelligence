import { ExternalLink, FileWarning } from "lucide-react";

import { getDocumentFileUrl } from "../services/api";

function isPdf(fileType, fileName) {
  return (
    /pdf/i.test(fileType || "") ||
    /\.pdf$/i.test(fileName || "")
  );
}

function isImage(fileType, fileName) {
  return (
    /^image\//i.test(fileType || "") ||
    /png|jpe?g/i.test(fileType || "") ||
    /\.(png|jpe?g)$/i.test(fileName || "")
  );
}

export default function DocumentPreview({
  document,
}) {
  const fileUrl =
    document
      ? getDocumentFileUrl(document.document_id)
      : null;

  return (
    <section className="panel">

      <div className="section-title">
        Original document
      </div>

      <div className="section-description">
        Compare the source scan against the
        extracted fields beside it.
      </div>


      {document && fileUrl && (
        <div className="document-preview-toolbar">
          <a
            href={fileUrl}
            target="_blank"
            rel="noopener noreferrer"
            className="document-preview-open-link"
          >
            <ExternalLink size={16} />
            Open full screen to zoom
          </a>
        </div>
      )}
      <div className="document-preview">

        {!document ? (
          <div className="document-preview-empty">
            No document selected.
          </div>
        ) : !fileUrl ? (
          <div className="document-preview-empty">
            <FileWarning size={16} />
            Preview is not available in mock mode.
          </div>
        ) : isPdf(document.fileType, document.fileName) ? (
          <iframe
            title="Original document"
            src={fileUrl}
            className="document-preview-frame"
          />
        ) : isImage(document.fileType, document.fileName) ? (
          <img
            src={fileUrl}
            alt={document.fileName || "Uploaded document"}
            className="document-preview-image"
          />
        ) : (
          <div className="document-preview-empty">
            <FileWarning size={16} />
            Preview is not available for this file type.
          </div>
        )}

      </div>

    </section>
  );
}
