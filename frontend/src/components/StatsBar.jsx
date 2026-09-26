export default function StatsBar({
  stats,
}) {
  return (
    <section className="kpi-grid">

      {/* Documents processed */}

      <div className="kpi-card">

        <div className="kpi-label">
          Documents processed
        </div>

        <div className="kpi-value">
          {stats?.documentsProcessed ?? 0}
        </div>

        <div className="kpi-foot">
          This transaction
        </div>

      </div>


      {/* Fields flagged */}

      <div className="kpi-card">

        <div className="kpi-label">
          Fields flagged
        </div>

        <div className="kpi-value">
          {stats?.fieldsFlagged ?? 0}
        </div>

        <div className="kpi-foot">
          Below the review threshold
        </div>

      </div>


      {/* Mismatches caught */}

      <div className="kpi-card">

        <div className="kpi-label">
          Mismatches caught
        </div>

        <div className="kpi-value">
          {stats?.mismatchesCaught ?? 0}
        </div>

        <div className="kpi-foot">
          This transaction's validations
        </div>

      </div>


      {/* Average confidence */}

      <div className="kpi-card">

        <div className="kpi-label">
          Avg. confidence
        </div>

        <div className="kpi-value">
          {stats?.avgConfidence ?? 0}%
        </div>

        <div className="kpi-foot">
          Processed fields
        </div>

      </div>

    </section>
  );
}