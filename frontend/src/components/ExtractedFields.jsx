import FieldSuggestionInput from "./FieldSuggestionInput";

const SOURCE_ENGINE_LABELS = {
  gemini_vision:
    "Read from the image by Gemini (handwritten / low-confidence fallback)",
  "ocr_text+gemini":
    "Extracted from OCR text by Gemini",
  ocr_text_rules_only:
    "Extracted from OCR text by rules only (Gemini not configured)",
};

export default function ExtractedFields({
  fields = [],
  onFieldChange,
  sourceEngine = null,
}) {
  return (
    <section className="panel">

      <div className="section-title">
        Extracted fields — supplier invoice
      </div>

      <div className="section-description">
        OCR confidence per field. Fields below
        the confidence threshold require review.
      </div>

      {sourceEngine && (
        <div className="extraction-source">
          {SOURCE_ENGINE_LABELS[sourceEngine] ||
            sourceEngine}
        </div>
      )}


      <div className="table-wrapper">

        <table className="fields-table">

          <thead>
            <tr>
              <th>Field</th>
              <th>Value</th>
              <th>Confidence</th>
              <th>Status</th>
            </tr>
          </thead>


          <tbody>

            {fields.length === 0 ? (
              <tr>
                <td
                  colSpan="4"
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
                  Number(
                    field.confidence || 0
                  ) < 0.75;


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