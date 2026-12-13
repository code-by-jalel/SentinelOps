import type { ReactNode } from 'react';
import { useState } from 'react';
import { EventTimeline, ErrorState, LoadingState, type DataPageProps } from '../components/Shared';
import type { EventItem, EventSeverity } from '../types';

const severities: Array<'ALL' | EventSeverity> = ['ALL', 'INFO', 'LOW', 'MEDIUM', 'HIGH', 'CRITICAL'];

export function Security({ events, loading, error, onRetry }: DataPageProps) {
  const [severityFilter, setSeverityFilter] = useState<'ALL' | EventSeverity>('ALL');
  const [selectedEvent, setSelectedEvent] = useState<EventItem | null>(null);
  const securityEvents = events
    .filter((event) => event.source === 'security')
    .filter((event) => severityFilter === 'ALL' || event.severity === severityFilter)
    .sort((left, right) => right.timestamp.localeCompare(left.timestamp));

  if (loading) return <PageFrame><LoadingState label="Loading security events" /></PageFrame>;
  if (error) return <PageFrame><ErrorState message={error} onRetry={onRetry} /></PageFrame>;

  return (
    <PageFrame>
      <div className="page-title-row">
        <div><div className="eyebrow">THREAT SIGNALS</div><h2 className="welcome">Security events</h2></div>
        <label className="filter-control">Severity
          <select onChange={(event) => setSeverityFilter(event.target.value as 'ALL' | EventSeverity)} value={severityFilter}>
            {severities.map((severity) => <option key={severity} value={severity}>{severity === 'ALL' ? 'All severities' : severity}</option>)}
          </select>
        </label>
      </div>
      <section className="panel">
        <div className="panel-heading"><h2>Security event stream</h2><span className="muted count-label">{securityEvents.length} shown</span></div>
        {securityEvents.length === 0 ? (
          <div className="empty-state"><h3>No matching security events</h3><p>Try a different severity or wait for new security signals.</p></div>
        ) : (
          <EventTimeline events={securityEvents} onSelectEvent={setSelectedEvent} />
        )}
      </section>

      {selectedEvent && (
        <div className="overlay" onClick={() => setSelectedEvent(null)}>
          <section
            aria-labelledby="security-event-title"
            aria-modal="true"
            className="drawer"
            onClick={(event) => event.stopPropagation()}
            role="dialog"
          >
            <button aria-label="Close event details" className="close" onClick={() => setSelectedEvent(null)} type="button">×</button>
            <div className="eyebrow">SECURITY EVENT</div>
            <h2 id="security-event-title">{selectedEvent.event_type}</h2>
            <p className="incident-id">{selectedEvent.event_id}</p>
            <EventTimeline events={[selectedEvent]} />
          </section>
        </div>
      )}
    </PageFrame>
  );
}

function PageFrame({ children }: { children: ReactNode }) {
  return <div className="content page-content">{children}</div>;
}