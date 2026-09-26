import ConfidenceText from "./ConfidenceText";
import { DOUBTFUL_CHAR_CONFIDENCE } from "../utils/review";

function percent(value) {
  return value === null || value === undefined
    ? "—"
    : `${Math.round(value * 100)}%`;
}

/*
  The full OCR text of the selected document, laid out as on the
  page, with doubtful characters highlighted - the character-level
  view behind the per-field OCR confidence.
*/
export default function OcrTextView({ ocr }) {
  if (!ocr || !ocr.text) {
    return null;
  }

  return (
    <section className="panel">

      <div className="section-title">
        OCR text
      </div>

      <div className="section-description">
        What OCR read, laid out as on the page. Characters read with
        under {Math.round(DOUBTFUL_CHAR_CONFIDENCE * 100)}% confidence
        are highlighted; hover one to see its confidence.
      </div>

      <dl className="ocr-summary">
        <div>
          <dt>Characters</dt>
          <dd>{percent(ocr.charConfidence)}</dd>
        </div>
        <div>
          <dt>Doubtful characters</dt>
          <dd>{percent(ocr.lowConfidenceCharRatio)}</dd>
        </div>
        <div>
          <dt>Page average</dt>
          <dd>{percent(ocr.pageConfidence)}</dd>
        </div>
        <div>
          <dt>Low-confidence lines</dt>
          <dd>{percent(ocr.lowConfidenceTextRatio)}</dd>
        </div>
      </dl>

      <details className="ocr-text-details">
        <summary>Show OCR text</summary>
        <pre className="ocr-text">
          <ConfidenceText
            text={ocr.text}
            charConfidences={ocr.charConfidences}
          />
        </pre>
      </details>

    </section>
  );
}
