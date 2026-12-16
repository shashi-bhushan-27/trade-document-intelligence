import FieldSuggestionInput from "./FieldSuggestionInput";
import OcrRead from "./OcrRead";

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


export default function ExtractedFields({
  fields = [],
  onFieldChange,
  sourceEngine = null,
  documentName = null,
}) {
  const source = describeSource(sourceEngine);

  return (
    <section className="panel">

      <div className="section-title">
        Key fields{documentName ? ` — ${documentName}` : ""}
      </div>

      <div className="section-description">
        The fields cross-document checks rely on. Confidence is how sure
        extraction is of each value; OCR read is how clearly those
        characters were recognized. Every value can be edited; fields
        below the review threshold need a reviewer.
      </div>

      {source && (
        <div className="extraction-source">
          {source}
        </div>
      )}


      <div className="table-wrapper key-fields-table-wrapper">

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

                      <div className="field-with-adornment">

                        {field.currency && (
                          <span className="field-adornment">
                            {field.currency === "INR" ? "₹" : field.currency}
                          </span>
                        )}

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

                        {field.unit && (
                          <span className="field-adornment">
                            {field.unit}
                          </span>
                        )}

                      </div>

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


      {/* Mobile-friendly Key Fields cards */}
      <div className="key-field-cards" aria-label="Key fields">

        {fields.length === 0 ? (
          <div className="empty-table">
            No extracted fields available.
          </div>
        ) : (
          fields.map((field) => {
            const percentage = Math.round(
              Number(field.confidence || 0) * 100
            );

            const needsReview = field.needsReview;

            return (
              <article className="key-field-card" key={field.key}>

                <div className="key-field-card-heading">
                  <span className="key-field-card-label">
                    {field.label}
                  </span>

                  <span
                    className={`key-field-card-status ${
                      needsReview ? "needs-review" : "accepted"
                    }`}
                  >
                    {needsReview ? "Needs review" : "Accepted"}
                  </span>
                </div>

                <div className="key-field-card-value">
                  <div className="field-with-adornment">

                    {field.currency && (
                      <span className="field-adornment">
                        {field.currency === "INR" ? "₹" : field.currency}
                      </span>
                    )}

                    <FieldSuggestionInput
                      fieldKey={field.key}
                      label={field.label}
                      value={field.value}
                      onChange={(value) =>
                        onFieldChange(field.key, value)
                      }
                    />

                    {field.unit && (
                      <span className="field-adornment">
                        {field.unit}
                      </span>
                    )}

                  </div>
                </div>

                <div className="key-field-card-details">

                  <div className="key-field-card-detail">
                    <span className="key-field-card-caption">
                      Confidence
                    </span>

                    <span className={needsReview ? "confidence low" : "confidence"}>
                      {percentage}%
                    </span>
                  </div>

                  <div className="key-field-card-detail key-field-card-ocr">
                    <span className="key-field-card-caption">
                      OCR read
                    </span>

                    <OcrRead ocrRead={field.ocrRead} />
                  </div>

                </div>

              </article>
            );
          })
        )}

      </div>
    </section>
  );
}
