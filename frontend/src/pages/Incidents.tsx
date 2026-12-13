import type { ReactNode } from 'react';
import { useState } from 'react';
import { useLocation, useNavigate } from 'react-router-dom';
import { EmptyState, ErrorState, IncidentStatus, LoadingState, Timestamp, type DataPageProps } from '../components/Shared';

export function Incidents({ incidents, loading, error, onRetry }: DataPageProps) {
  const [statusFilter, setStatusFilter] = useState('all');
  const navigate = useNavigate();
  const { search } = useLocation();
  const filtered = statusFilter === 'all'
    ? incidents
    : incidents.filter((incident) => incident.status === statusFilter);

  if (loading) return <PageFrame><LoadingState label="Loading incidents" /></PageFrame>;
  if (error) return <PageFrame><ErrorState message={error} onRetry={onRetry} /></PageFrame>;

  return (
    <PageFrame>
      <div className="page-title-row">
        <div><div className="eyebrow">OPERATIONS</div><h2 className="welcome">Incidents</h2></div>
        <label className="filter-control">Status
          <select onChange={(event) => setStatusFilter(event.target.value)} value={statusFilter}>
            <option value="all">All statuses</option>
            <option value="active">Active</option>
            <option value="resolved">Resolved</option>
          </select>
        </label>
      </div>
      <section className="panel">
        <div className="panel-heading"><h2>Incident history</h2><span className="muted count-label">{filtered.length} shown</span></div>
        {filtered.length === 0 ? (
          <EmptyState title="No matching incidents" message="Try another status filter or wait for new incidents." />
        ) : (
          <div className="table-list">
            {filtered.map((incident) => (
              <button
                className="list-row incident-row"
                key={incident.incident_id}
                onClick={() => navigate(`/incidents/${encodeURIComponent(incident.incident_id)}${search}`)}
                type="button"
              >
                <span><strong>{incident.service}</strong><small>{incident.incident_id}</small></span>
                <IncidentStatus status={incident.status} />
                <Timestamp value={incident.started_at} />
                <span className="row-summary">{incident.report?.summary ?? 'No analysis report'}</span>
              </button>
            ))}
          </div>
        )}
      </section>
    </PageFrame>
  );
}

function PageFrame({ children }: { children: ReactNode }) {
  return <div className="content page-content">{children}</div>;
}