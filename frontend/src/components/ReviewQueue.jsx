export default function ReviewQueue({
  transactions = [],
  onOpenTransaction,
}) {
  const reviewItems =
    transactions.flatMap(
      (transaction) =>
        (transaction.extractedFields ||
          [])
          .filter(
            (field) =>
              Number(
                field.confidence || 0
              ) < 0.75
          )
          .map((field) => ({
            transactionId:
              transaction.id,

            transactionLabel:
              transaction.label,

            field,
          }))
    );


  return (
    <section className="panel">

      <div className="section-title">
        Review queue
      </div>

      <div className="section-description">
        Low-confidence fields that require reviewer attention.
      </div>


      {reviewItems.length === 0 ? (
        <div className="no-review">
          No fields currently require review.
        </div>
      ) : (
        <div className="review-list">

          {reviewItems.map(
            (item) => (
              <button
                type="button"
                className="review-item"
                key={`${item.transactionId}-${item.field.key}`}
                onClick={() =>
                  onOpenTransaction(
                    item.transactionId
                  )
                }
              >

                <div>

                  <strong>
                    {item.transactionLabel}
                  </strong>

                  <div>
                    {item.field.label}
                  </div>

                  <div>
                    Current value:{" "}
                    {item.field.value}
                  </div>

                </div>


                <span className="confidence low">
                  {Math.round(
                    Number(
                      item.field.confidence
                    ) * 100
                  )}%
                </span>

              </button>
            )
          )}

        </div>
      )}

    </section>
  );
}