import {
  Save,
} from "lucide-react";

export default function ReviewerCorrection({
  field,
  onSave,
  saving = false,
}) {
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
              Original OCR value
            </div>

            <div className="correction-value">
              {field.originalValue}
            </div>
          </div>


          <div>
            <div className="correction-label">
              Current value
            </div>

            <div className="correction-value">
              {field.value}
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
              : "Save correction"}
          </button>

        </div>
      )}

    </section>
  );
}