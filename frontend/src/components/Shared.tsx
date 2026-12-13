import type { MutableRefObject } from 'react';
import type { EventItem, EventSeverity, Incident, IncidentStatus } from '../types';

export interface DataPageProps {
  events: EventItem[];
  incidents: Incident[];
  loading: boolean;
  error: string | null;
  onRetry: () => void;
  onRefresh: () => void;
}

export function LoadingState({ label = 'Loading data' }: { label?: string }) {
  return (
    <div aria-label={label} aria-live="polite" className="loading-state" role="status">
      <span className="skeleton skeleton-heading" />
      <span className="skeleton" />
      <span className="skeleton skeleton-short" />
    </div>
  );
}

export function ErrorState({ message, onRetry }: { message: string; onRetry: () => void }) {
  return (
    <section className="state-panel error-state" role="alert">
      <h2>Data unavailable</h2>
      <p>{message}</p>
      <button className="action-button" onClick={onRetry} type="button">Retry</button>
    </section>
  );
}

export function EmptyState({ title, message }: { title: string; message: string }) {
  return (
    <div className="empty-state">
      <h3>{title}</h3>
      <p>{message}</p>
    </div>
  );
}

export function Timestamp({ value }: { value: string }) {
  const date = new Date(value);
  const display = Number.isNaN(date.getTime()) ? value : date.toLocaleString();

  return <time dateTime={value} title={`UTC: ${value}`}>{display}</time>;
}

export function SeverityTag({ severity }: { severity: EventSeverity | string }) {
  const style = ['info', 'low', 'medium', 'high', 'critical'].includes(severity.toLowerCase())
    ? severity.toLowerCase()
    : 'unknown';

  return <span className={`severity ${style}`}>{severity}</span>;
}

export function IncidentStatus({ status }: { status: IncidentStatus | null }) {
  if (status === null) return <span className="status-tag">—</span>;
  return <span className={`status-tag ${status.toLowerCase()}`}>{status}</span>;
}

interface EventTimelineProps {
  events: EventItem[];
  highlightedEventId?: string | null;
  onSelectEvent?: (event: EventItem) => void;
  eventRefs?: MutableRefObject<Record<string, HTMLElement | null>>;
}

export function EventTimeline({
  events,
  highlightedEventId,
  onSelectEvent,
  eventRefs,
}: EventTimelineProps) {
  const chronological = [...events].sort((left, right) => left.timestamp.localeCompare(right.timestamp));

  if (chronological.length === 0) {
    return <EmptyState title="No events" message="There are no events available for this view." />;
  }

  return (
    <div className="event-timeline">
      {chronological.map((event) => (
        <EventCard
          event={event}
          highlighted={event.event_id === highlightedEventId}
          key={event.event_id}
          onSelect={onSelectEvent}
          refCallback={eventRefs
            ? (element) => { eventRefs.current[event.event_id] = element; }
            : undefined}
        />
      ))}
    </div>
  );
}

function EventCard({
  event,
  highlighted,
  onSelect,
  refCallback,
}: {
  event: EventItem;
  highlighted: boolean;
  onSelect?: (event: EventItem) => void;
  refCallback?: (element: HTMLElement | null) => void;
}) {
  const className = `event-card severity-border-${event.severity.toLowerCase()}${highlighted ? ' highlighted' : ''}`;
  const attributes = event.attributes ? Object.entries(event.attributes) : [];
  const contents = (
    <>
      <div className="event-heading">
        <div>
          <strong>{event.event_type}</strong>
          <span className="event-service">{event.service} · {event.source}</span>
        </div>
        <SeverityTag severity={event.severity} />
      </div>
      <p className="event-message">{event.message}</p>
      <div className="event-meta">
        <Timestamp value={event.timestamp} />
        {event.host && <span>Host: {event.host}</span>}
        {event.environment && <span>Environment: {event.environment}</span>}
        {event.trace_id && <span>Trace: {event.trace_id}</span>}
      </div>
      {attributes.length > 0 && (
        <dl className="attribute-list">
          {attributes.map(([key, value]) => (
            <div key={key}>
              <dt>{key}</dt>
              <dd>{formatAttribute(value)}</dd>
            </div>
          ))}
        </dl>
      )}
    </>
  );

  if (onSelect) {
    return (
      <button
        className={`${className} event-card-button`}
        onClick={() => onSelect(event)}
        ref={(element) => refCallback?.(element)}
        type="button"
      >
        {contents}
      </button>
    );
  }

  return (
    <article className={className} ref={(element) => refCallback?.(element)}>
      {contents}
    </article>
  );
}

function formatAttribute(value: unknown): string {
  if (typeof value === 'string') return value;
  if (value === null || typeof value !== 'object') return String(value);
  return JSON.stringify(value) ?? String(value);
}