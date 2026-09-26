/*
  Whether a field needs reviewer attention.

  The backend decides this from its one configured threshold
  (CONFIDENCE_THRESHOLD) and sends it as needs_review, so the UI
  and the document status never disagree. Mock data has no such
  flag, so it falls back to a fixed cut-off.
*/

const MOCK_REVIEW_THRESHOLD = 0.75;

// Matches backend/ocr_confidence.py:LOW_CHAR_CONFIDENCE.
export const DOUBTFUL_CHAR_CONFIDENCE = 0.85;

export function fieldNeedsReview(field) {
  if (!field) {
    return false;
  }

  if (typeof field.needs_review === "boolean") {
    return field.needs_review;
  }

  if (typeof field.needsReview === "boolean") {
    return field.needsReview;
  }

  return (
    Number(field.confidence || 0) <
    MOCK_REVIEW_THRESHOLD
  );
}


export function formatFieldLabel(key = "") {
  return key
    .replace(/_/g, " ")
    .replace(/\b\w/g, (char) => char.toUpperCase());
}
