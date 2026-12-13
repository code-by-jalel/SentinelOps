import type { ReactNode } from 'react';
import { useLocation, useNavigate } from 'react-router-dom';
import { EmptyState, ErrorState, IncidentStatus, LoadingState, SeverityTag, Timestamp, type DataPageProps } from '../components/Shared';
import { isOpen } from '../types';

export function Overview({ events, incidents, loading, error, onRetry }: DataPageProps) {
  const navigate = useNavigate();
  const { search } = useLocation();

  if (loading) return <PageFrame><LoadingState label="Loading operations overview" /></PageFrame>;
  if (error) return <PageFrame><ErrorState message={error} onRetry={onRetry} /></PageFrame>;

  const services = new Set(events.map((event) => event.service));
  const highEvents = events.filter((event) => event.severity === 'HIGH' || event.severity === 'CRITICAL');
  const securityEvents = events.filter((event) => event.source === 'security');
  const openIncidents = incidents.filter((incident) => isOpen(incident.status));

  return (
    <PageFrame>
      <div className="eyebrow">OPERATIONS OVERVIEW</div>
      <h2 className="welcome">System health at a glance</h2>
      <p className="muted">Live operational signals across observed services.</p>

      <section aria-label="Operations metrics" className="metrics overview-metrics">
        <Metric label="Open incidents" value={openIncidents.length} />
        <Metric label="Services observed" value={services.size} />
        <Metric label="High / critical events" value={highEvents.length} />
        <Metric label="Security events" value={securityEvents.length} />
      </section>

      <section className="panel">
        <div className="panel-heading"><h2>Recent incidents</h2><button className="text-button" onClick={() => navigate(`/incidents${search}`)} type="button">All incidents</button></div>
        {incidents.length === 0 ? (
          <EmptyState title="No incidents" message="New incidents will appear here when the backend reports them." />
        ) : (
          <div className="table-list">
            {incidents.slice(0, 6).map((incident) => (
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

      <section className="panel">
        <div className="panel-heading"><h2>Recent events</h2><span className="muted count-label">{events.length} total</span></div>
        {events.length === 0 ? (
          <EmptyState title="No events" message="Waiting for events from monitoring and security sources." />
        ) : (
          <div className="table-list">
            {[...events].sort((a, b) => b.timestamp.localeCompare(a.timestamp)).slice(0, 8).map((event) => (
              <div className="list-row event-row" key={event.event_id}>
                <span><strong>{event.event_type}</strong><small>{event.service} · {event.source}</small></span>
                <SeverityTag severity={event.severity} />
                <Timestamp value={event.timestamp} />
                <span className="row-summary">{event.message}</span>
              </div>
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

function Metric({ label, value }: { label: string; value: number }) {
  return <article><span>{label}</span><strong>{value}</strong></article>;
}