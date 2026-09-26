import ConfidenceText from "./ConfidenceText";

/*
  What OCR actually read for a value (its characters, doubtful ones
  highlighted) and how confidently.
*/
export default function OcrRead({ ocrRead, compact = false }) {
  if (!ocrRead) {
    return (
      <span
        className="ocr-read-missing"
        title="This value does not appear in the OCR text - it was read from the image, or entered by a reviewer."
      >
        Not in OCR text
      </span>
    );
  }

  const confidence = Math.round(ocrRead.confidence * 100);
  const lowest = Math.round(ocrRead.minCharConfidence * 100);

  return (
    <div className={compact ? "ocr-read compact" : "ocr-read"}>
      <span className="ocr-read-text">
        <ConfidenceText
          text={ocrRead.text}
          charConfidences={ocrRead.charConfidences}
        />
      </span>
      <span className="ocr-read-stats">
        {compact
          ? `OCR ${confidence}%`
          : `${confidence}% · lowest char ${lowest}%`}
      </span>
    </div>
  );
}
