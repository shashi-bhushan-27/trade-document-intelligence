export default function ExtractedFields({
  fields = [],
  onFieldChange,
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
                        <input
                          className="field-input"
                          value={
                            field.value ?? ""
                          }
                          onChange={(
                            event
                          ) =>
                            onFieldChange(
                              field.key,
                              event.target.value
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