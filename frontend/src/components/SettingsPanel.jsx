import { useState } from "react";
import { Sun, Moon } from "lucide-react";

export default function SettingsPanel({
  theme = "light",
  onThemeChange = () => {},
}) {
  const [
    confidenceThreshold,
    setConfidenceThreshold,
  ] = useState(75);

  const [
    tolerance,
    setTolerance,
  ] = useState(5);

  const currentTheme = theme === "dark" ? "dark" : "light";

  return (
    <section className="panel settings-panel">

      <div className="section-title">
        Settings
      </div>

      <div className="section-description">
        Customize the appearance and review settings of your dashboard.
      </div>

      {/* APPEARANCE */}

      <div className="appearance-settings">

        <div className="appearance-heading">
          <div>
            <h3>Appearance</h3>
            <p>Choose how Trade Doc Intelligence looks on your device.</p>
          </div>
        </div>

        <div
          className="theme-switch"
          role="group"
          aria-label="Choose color theme"
        >

          <button
            type="button"
            className={
              currentTheme === "light"
                ? "theme-option active"
                : "theme-option"
            }
            aria-pressed={currentTheme === "light"}
            onClick={() => onThemeChange("light")}
          >
            <Sun size={19} />
            <span>Light</span>
          </button>

          <button
            type="button"
            className={
              currentTheme === "dark"
                ? "theme-option active"
                : "theme-option"
            }
            aria-pressed={currentTheme === "dark"}
            onClick={() => onThemeChange("dark")}
          >
            <Moon size={19} />
            <span>Dark</span>
          </button>

        </div>

        <div className="appearance-note">
          Your appearance preference is saved automatically.
        </div>

      </div>

      {/* REVIEW SETTINGS */}

      <div className="settings-review-section">

        <h3>Review configuration</h3>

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
              value={confidenceThreshold}
              onChange={(event) =>
                setConfidenceThreshold(event.target.value)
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
                setTolerance(event.target.value)
              }
            />
          </div>

        </div>

      </div>

    </section>
  );
}