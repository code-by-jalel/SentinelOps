import type { ReactNode } from 'react';
import { EmptyState, ErrorState, LoadingState, type DataPageProps } from '../components/Shared';

export function Recommendations({ incidents, loading, error, onRetry }: DataPageProps) {
  if (loading) return <PageFrame><LoadingState label="Loading recommendations" /></PageFrame>;
  if (error) return <PageFrame><ErrorState message={error} onRetry={onRetry} /></PageFrame>;

  const reports = incidents.flatMap((incident) => incident.report
    ? [{ incident, recommendations: incident.report.recommendations }]
    : []);

  return (
    <PageFrame>
      <div className="eyebrow">INCIDENT REPORTS</div>
      <h2 className="welcome">Recommendations</h2>
      <p className="muted">All suggested actions are advisory and require operator review.</p>
      {reports.length === 0 ? (
        <section className="panel">
          <EmptyState title="No recommendations yet" message="Recommendations appear when an incident has an analysis report." />
        </section>
      ) : reports.map(({ incident, recommendations }) => (
        <section className="panel recommendation-group" key={incident.incident_id}>
          <div className="panel-heading">
            <div><div className="eyebrow">{incident.service}</div><h2>{incident.incident_id}</h2></div>
            <span className="advisory-stamp">ADVISORY</span>
          </div>
          {recommendations.length === 0 ? (
            <EmptyState title="No recommendations" message="This report did not return suggested actions." />
          ) : recommendations.map((recommendation, index) => (
            <article className="recommendation-row" key={`${recommendation.action}-${index}`}>
              <div className="advisory-heading">
                <span className="recommendation-label">ADVISORY</span>
                <span className={`risk-badge risk-${recommendation.risk.toLowerCase()}`}>{recommendation.risk} risk</span>
              </div>
              <h3>{recommendation.action}</h3>
              <p>{recommendation.reason}</p>
            </article>
          ))}
        </section>
      ))}
    </PageFrame>
  );
}

function PageFrame({ children }: { children: ReactNode }) {
  return <div className="content page-content">{children}</div>;
}