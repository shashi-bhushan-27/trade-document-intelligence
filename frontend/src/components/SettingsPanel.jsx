import { useState } from "react";

export default function SettingsPanel() {
  const [
    confidenceThreshold,
    setConfidenceThreshold,
  ] = useState(75);

  const [
    tolerance,
    setTolerance,
  ] = useState(5);


  return (
    <section className="panel">

      <div className="section-title">
        Settings
      </div>

      <div className="section-description">
        Configure review and mismatch thresholds for the prototype.
      </div>


      <div className="correction-content">

        <div>
          <div className="correction-label">
            Low-confidence threshold
          </div>

          <input
            className="field-input"
            type="number"
            min="1"
            max="100"
            value={
              confidenceThreshold
            }
            onChange={(event) =>
              setConfidenceThreshold(
                event.target.value
              )
            }
          />
        </div>


        <div>
          <div className="correction-label">
            Mismatch tolerance
          </div>

          <input
            className="field-input"
            type="number"
            min="0"
            max="100"
            value={tolerance}
            onChange={(event) =>
              setTolerance(
                event.target.value
              )
            }
          />
        </div>

      </div>

    </section>
  );
}