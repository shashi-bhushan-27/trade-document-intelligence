import ConfidenceText from "./ConfidenceText";
import FieldSuggestionInput from "./FieldSuggestionInput";

/*
  source_engine is "<path>+<model>" (e.g. "ocr_text+openai/gpt-oss-120b",
  "vision+gemini-3.8-flash") or "ocr_text_rules_only".
*/
function describeSource(sourceEngine) {
  if (!sourceEngine) {
    return null;
  }

  if (sourceEngine === "ocr_text_rules_only") {
    return "Extracted from OCR text by rules only (no language model configured)";
  }

  const [path, model] = sourceEngine.split(/\+(.*)/s);

  if (path === "vision" || path === "gemini_vision") {
    return `Read from the image by ${model || "Gemini"} (handwritten / low-confidence fallback)`;
  }

  if (path === "ocr_text") {
    return `Extracted from OCR text by ${model || "a language model"}`;
  }

  return sourceEngine;
}


function OcrRead({ ocrRead }) {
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

  return (
    <div className="ocr-read">
      <span className="ocr-read-text">
        <ConfidenceText
          text={ocrRead.text}
          charConfidences={ocrRead.charConfidences}
        />
      </span>
      <span className="ocr-read-stats">
        {Math.round(ocrRead.confidence * 100)}% · lowest char{" "}
        {Math.round(ocrRead.minCharConfidence * 100)}%
      </span>
    </div>
  );
}


export default function ExtractedFields({
  fields = [],
  onFieldChange,
  sourceEngine = null,
}) {
  const source = describeSource(sourceEngine);

  return (
    <section className="panel">

      <div className="section-title">
        Extracted fields — supplier invoice
      </div>

      <div className="section-description">
        Confidence is how sure extraction is of each value; OCR read is
        how clearly those characters were recognized. Fields below the
        review threshold need a reviewer.
      </div>

      {source && (
        <div className="extraction-source">
          {source}
        </div>
      )}


      <div className="table-wrapper">

        <table className="fields-table">

          <thead>
            <tr>
              <th>Field</th>
              <th>Value</th>
              <th>Confidence</th>
              <th>OCR read</th>
              <th>Status</th>
            </tr>
          </thead>


          <tbody>

            {fields.length === 0 ? (
              <tr>
                <td
                  colSpan="5"
                  className="empty-table"
                >
                  No extracted fields available.
                </td>
              </tr>
            ) : (
              fields.map((field) => {

                const percentage =
                  Math.round(
                    Number(
                      field.confidence || 0
                    ) * 100
                  );

                const needsReview =
                  field.needsReview;


                return (
                  <tr
                    key={field.key}
                  >

                    <td>
                      {field.label}
                    </td>


                    <td>

                      {needsReview ? (
                        <FieldSuggestionInput
                          fieldKey={field.key}
                          label={field.label}
                          value={field.value}
                          onChange={(value) =>
                            onFieldChange(
                              field.key,
                              value
                            )
                          }
                        />
                      ) : (
                        field.value
                      )}

                    </td>


                    <td>

                      <span
                        className={
                          needsReview
                            ? "confidence low"
                            : "confidence"
                        }
                      >
                        {percentage}%
                      </span>

                    </td>


                    <td>
                      <OcrRead ocrRead={field.ocrRead} />
                    </td>


                    <td>

                      <span
                        className={
                          needsReview
                            ? "status review"
                            : "status accepted"
                        }
                      >
                        {needsReview
                          ? "Needs review"
                          : "Accepted"}
                      </span>

                    </td>

                  </tr>
                );
              })
            )}

          </tbody>

        </table>

      </div>

    </section>
  );
}
