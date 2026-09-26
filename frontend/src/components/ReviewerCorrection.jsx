import {
  Save,
  Undo2,
} from "lucide-react";

/*
  Everything the reviewer has changed on this document - key fields,
  printed fields and item cells - saved in one go. With nothing
  changed, the first field below the review threshold can be
  confirmed as correct.
*/
export default function ReviewerCorrection({
  pendingChanges = [],
  field,
  onSave,
  onDiscard,
  saving = false,
}) {
  const count = pendingChanges.length;

  if (count > 0) {
    return (
      <section className="panel review-panel">

        <div className="section-title">
          Reviewer corrections
        </div>

        <ul className="pending-changes">
          {pendingChanges.map((change) => (
            <li key={change.id}>
              <span className="pending-change-label">
                {change.label}
              </span>
              <span className="pending-change-values">
                <s>{change.original || "(empty)"}</s>
                {" → "}
                <strong>{change.current || "(empty)"}</strong>
              </span>
            </li>
          ))}
        </ul>

        <div className="pending-actions">
          <button
            type="button"
            className="secondary-btn"
            onClick={onDiscard}
            disabled={saving}
          >
            <Undo2 size={15} />
            Discard
          </button>

          <button
            type="button"
            className="primary-btn"
            onClick={onSave}
            disabled={saving}
          >
            <Save size={15} />
            {saving
              ? "Saving..."
              : count === 1
                ? "Save change"
                : `Save ${count} changes`}
          </button>
        </div>

      </section>
    );
  }

  return (
    <section className="panel review-panel">

      <div className="section-title">
        Reviewer correction
      </div>


      {!field ? (
        <div className="no-review">
          No field currently requires review.
        </div>
      ) : (
        <div className="correction-content">

          <div>
            <div className="correction-label">
              {field.label}
            </div>

            <div className="correction-value">
              {field.value || "(empty)"}
            </div>
          </div>


          <div>
            <div className="correction-label">
              Confidence
            </div>

            <div className="confidence low">
              {Math.round(
                Number(
                  field.confidence
                ) * 100
              )}%
            </div>
          </div>


          <button
            type="button"
            className="primary-btn"
            onClick={onSave}
            disabled={saving}
          >
            <Save size={15} />

            {saving
              ? "Saving..."
              : "Confirm value"}
          </button>

        </div>
      )}

    </section>
  );
}
