import type { Report } from '../types';
import { Timestamp } from './Shared';

interface ReportPanelProps {
  report: Report | null;
  onEvidenceSelect: (eventId: string) => void;
  highlightedEventId: string | null;
}

export function ReportPanel({ report, onEvidenceSelect, highlightedEventId }: ReportPanelProps) {
  if (!report) {
    return (
      <section className="panel report-panel">
        <div className="panel-heading">
          <div>
            <div className="eyebrow">AI INVESTIGATION</div>
            <h2>Analysis not available</h2>
          </div>
        </div>
        <p className="muted">Run an analysis to review ranked hypotheses and advisory recommendations.</p>
      </section>
    );
  }

  return (
    <section className="panel report-panel">
      <div className="panel-heading">
        <div>
          <div className="eyebrow">AI INVESTIGATION</div>
          <h2>Analysis report</h2>
        </div>
        <span className="report-time">Generated <Timestamp value={report.generated_at} /></span>
      </div>
      <p className="report-summary">{report.summary}</p>

      <section className="report-section">
        <h3>Probable causes</h3>
        {report.probable_causes.length === 0 ? (
          <p className="muted">No hypotheses were returned.</p>
        ) : report.probable_causes.map((cause, index) => {
          const score = Math.max(0, Math.min(1, cause.confidence));
          return (
            <article className="hypothesis" key={`${cause.cause}-${index}`}>
              <div className="recommendation-label">HYPOTHESIS</div>
              <p>{cause.cause}</p>
              <div aria-label={`Ranking score ${Math.round(score * 100)} percent`} className="confidence-track">
                <span style={{ width: `${score * 100}%` }} />
              </div>
              <small className="confidence-caption">{Math.round(score * 100)}% · ranking score, not a probability</small>
              {cause.evidence_event_ids.length > 0 && (
                <div className="evidence-list">
                  <span>Evidence</span>
                  {cause.evidence_event_ids.map((eventId) => (
                    <button
                      aria-pressed={highlightedEventId === eventId}
                      className="evidence-link"
                      key={eventId}
                      onClick={() => onEvidenceSelect(eventId)}
                      type="button"
                    >
                      {eventId}
                    </button>
                  ))}
                </div>
              )}
            </article>
          );
        })}
      </section>

      <section className="report-section">
        <h3>Recommendations</h3>
        {report.recommendations.length === 0 ? (
          <p className="muted">No recommendations were returned.</p>
        ) : report.recommendations.map((recommendation, index) => (
          <article className="advisory" key={`${recommendation.action}-${index}`}>
            <div className="advisory-heading">
              <span className="recommendation-label">ADVISORY</span>
              <span className={`risk-badge risk-${recommendation.risk.toLowerCase()}`}>
                {recommendation.risk} risk
              </span>
            </div>
            <p>{recommendation.action}</p>
            <small>{recommendation.reason}</small>
          </article>
        ))}
      </section>

      <section className="report-section">
        <h3>Limitations</h3>
        {report.limitations.length === 0 ? (
          <p className="muted">No limitations were reported.</p>
        ) : (
          <ul className="limitations-list">
            {report.limitations.map((limitation, index) => <li key={`${limitation}-${index}`}>{limitation}</li>)}
          </ul>
        )}
      </section>
    </section>
  );
}