import {
  fieldNeedsReview,
  formatFieldLabel,
} from "../utils/review";

/*
  Real transactions carry their fields per document
  ({ documents: [{ fields: { name: {...} } }] }); mock data
  carries a flat extractedFields list.
*/
function fieldsOf(transaction) {
  if (transaction.extractedFields?.length) {
    return transaction.extractedFields.map(
      (field) => ({
        ...field,
        documentKey: "mock",
      })
    );
  }

  return (transaction.documents || []).flatMap(
    (document) =>
      Object.entries(document.fields || {}).map(
        ([key, field]) => ({
          ...field,
          key,
          label: `${formatFieldLabel(key)} (${document.name || formatFieldLabel(document.type || "")})`,
          documentKey: document.document_id,
        })
      )
  );
}

export default function ReviewQueue({
  transactions = [],
  onOpenTransaction,
}) {
  const reviewItems =
    transactions.flatMap(
      (transaction) =>
        fieldsOf(transaction)
          .filter(fieldNeedsReview)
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
                key={`${item.transactionId}-${item.field.documentKey}-${item.field.key}`}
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
                    {item.field.value ?? "—"}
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