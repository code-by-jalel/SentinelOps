import type { ReactNode } from 'react';
import { useEffect, useState } from 'react';
import { useLocation, useNavigate } from 'react-router-dom';
import { EmptyState, ErrorState, IncidentStatus, LoadingState, Timestamp, type DataPageProps } from '../components/Shared';
import { api } from '../services/api';
import type { EventSeverity, Incident, IncidentStatus as IncidentStatusType } from '../types';

const PAGE_SIZE = 10;

export function Incidents({ incidents }: DataPageProps) {
  const [statusFilter, setStatusFilter] = useState<IncidentStatusType | 'all'>('all');
  const [serviceFilter, setServiceFilter] = useState('all');
  const [severityFilter, setSeverityFilter] = useState<EventSeverity | 'all'>('all');
  const [page, setPage] = useState(0);
  const [retryVersion, setRetryVersion] = useState(0);
  const [items, setItems] = useState<Incident[]>([]);
  const [count, setCount] = useState(0);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const navigate = useNavigate();
  const { search } = useLocation();

  useEffect(() => {
    let active = true;
    setLoading(true);
    setError(null);
    void api.listIncidents({
      status: statusFilter === 'all' ? undefined : statusFilter,
      service: serviceFilter === 'all' ? undefined : serviceFilter,
      severity: severityFilter === 'all' ? undefined : severityFilter,
      limit: PAGE_SIZE,
      offset: page * PAGE_SIZE,
    })
      .then((response) => {
        if (active) {
          setItems(response.items);
          setCount(response.count);
        }
      })
      .catch((cause: unknown) => {
        if (active) setError(cause instanceof Error ? cause.message : 'Unable to load incidents.');
      })
      .finally(() => {
        if (active) setLoading(false);
      });

    return () => { active = false; };
  }, [statusFilter, serviceFilter, severityFilter, page, retryVersion]);

  const services = [...new Set(incidents.map((incident) => incident.service))].sort();

  function changeFilter<T extends string>(
    setter: (value: T) => void,
    value: T,
  ) {
    setter(value);
    setPage(0);
  }

  if (loading) return <PageFrame><LoadingState label="Loading incidents" /></PageFrame>;
  if (error) {
    return (
      <PageFrame>
        <ErrorState message={error} onRetry={() => setRetryVersion((version) => version + 1)} />
      </PageFrame>
    );
  }

  return (
    <PageFrame>
      <div className="page-title-row">
        <div><div className="eyebrow">OPERATIONS</div><h2 className="welcome">Incidents</h2></div>
        <div className="incident-filters">
          <label className="filter-control">Status
            <select
              onChange={(event) => changeFilter(setStatusFilter, event.target.value as IncidentStatusType | 'all')}
              value={statusFilter}
            >
              <option value="all">All statuses</option>
              <option value="ACTIVE">Active</option>
              <option value="ACKNOWLEDGED">Acknowledged</option>
              <option value="RESOLVED">Resolved</option>
              <option value="REOPENED">Reopened</option>
            </select>
          </label>
          <label className="filter-control">Service
            <select onChange={(event) => changeFilter(setServiceFilter, event.target.value)} value={serviceFilter}>
              <option value="all">All services</option>
              {services.map((service) => <option key={service} value={service}>{service}</option>)}
            </select>
          </label>
          <label className="filter-control">Severity
            <select
              onChange={(event) => changeFilter(setSeverityFilter, event.target.value as EventSeverity | 'all')}
              value={severityFilter}
            >
              <option value="all">All severities</option>
              <option value="INFO">Info</option>
              <option value="LOW">Low</option>
              <option value="MEDIUM">Medium</option>
              <option value="HIGH">High</option>
              <option value="CRITICAL">Critical</option>
            </select>
          </label>
        </div>
      </div>
      <section className="panel">
        <div className="panel-heading">
          <h2>Incident history</h2>
          <span className="muted count-label">Showing {items.length} of {count}</span>
        </div>
        {items.length === 0 ? (
          <EmptyState title="No matching incidents" message="Try another filter or wait for new incidents." />
        ) : (
          <div className="table-list">
            {items.map((incident) => (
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
        {count > PAGE_SIZE && (
          <div className="pagination-controls">
            <button className="action-button" disabled={page === 0} onClick={() => setPage((value) => value - 1)} type="button">
              Previous
            </button>
            <span className="muted">Page {page + 1} of {Math.ceil(count / PAGE_SIZE)}</span>
            <button
              className="action-button"
              disabled={(page + 1) * PAGE_SIZE >= count}
              onClick={() => setPage((value) => value + 1)}
              type="button"
            >
              Next
            </button>
          </div>
        )}
      </section>
    </PageFrame>
  );
}

function PageFrame({ children }: { children: ReactNode }) {
  return <div className="content page-content">{children}</div>;
}
