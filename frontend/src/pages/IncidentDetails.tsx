import { useEffect, useRef, useState, type FormEvent } from 'react';
import { Link, useLocation, useParams } from 'react-router-dom';
import { ErrorState, EventTimeline, IncidentStatus, LoadingState, Timestamp } from '../components/Shared';
import { ReportPanel } from '../components/ReportPanel';
import { ApiError, api } from '../services/api';
import { ALLOWED_TRANSITIONS, type EventItem, type IncidentDetail as IncidentDetailType, type IncidentStatus as IncidentStatusType } from '../types';

interface IncidentDetailsProps {
  onAnalysisChange: (running: boolean) => void;
  onRefresh: () => void;
}

export function IncidentDetails({ onAnalysisChange, onRefresh }: IncidentDetailsProps) {
  const { id = '' } = useParams();
  const { search } = useLocation();
  const [incident, setIncident] = useState<IncidentDetailType | null>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [reloadVersion, setReloadVersion] = useState(0);
  const [analysisError, setAnalysisError] = useState<string | null>(null);
  const [analyzing, setAnalyzing] = useState(false);
  const [transitioning, setTransitioning] = useState(false);
  const [selectedStatus, setSelectedStatus] = useState<IncidentStatusType | null>(null);
  const [reason, setReason] = useState('');
  const [transitionError, setTransitionError] = useState<string | null>(null);
  const [highlightedEventId, setHighlightedEventId] = useState<string | null>(null);
  const eventRefs = useRef<Record<string, HTMLElement | null>>({});

  useEffect(() => {
    let active = true;
    setLoading(true);
    setIncident(null);
    setError(null);
    setSelectedStatus(null);
    setReason('');
    setTransitionError(null);
    setHighlightedEventId(null);
    eventRefs.current = {};

    void api.incident(id)
      .then((result) => {
        if (active) setIncident(result);
      })
      .catch((cause: unknown) => {
        if (active) setError(cause instanceof Error ? cause.message : 'Unable to load this incident.');
      })
      .finally(() => {
        if (active) setLoading(false);
      });

    return () => { active = false; };
  }, [id, reloadVersion]);

  async function analyzeIncident() {
    if (!incident || analyzing) return;
    setAnalyzing(true);
    onAnalysisChange(true);
    setAnalysisError(null);

    try {
      await api.analyze(incident.incident_id);
      const refreshed = await api.incident(incident.incident_id);
      setIncident(refreshed);
      onRefresh();
    } catch (cause: unknown) {
      setAnalysisError(cause instanceof Error ? cause.message : 'Analysis could not be completed.');
    } finally {
      setAnalyzing(false);
      onAnalysisChange(false);
    }
  }

  async function submitTransition(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    if (!incident || !selectedStatus || !reason.trim() || transitioning) return;
    setTransitioning(true);
    setTransitionError(null);
    try {
      const updated = selectedStatus === 'RESOLVED'
        ? await api.resolveIncident(incident.incident_id, reason.trim())
        : selectedStatus === 'REOPENED'
          ? await api.reopenIncident(incident.incident_id, reason.trim())
          : await api.updateStatus(incident.incident_id, selectedStatus, reason.trim());
      setIncident(updated);
      setSelectedStatus(null);
      setReason('');
      onRefresh();
    } catch (cause: unknown) {
      const message = cause instanceof Error ? cause.message : 'The incident status could not be updated.';
      setTransitionError(message);
      if (cause instanceof ApiError && cause.status === 409) {
        try {
          setIncident(await api.incident(incident.incident_id));
        } catch (refreshCause: unknown) {
          const refreshMessage = refreshCause instanceof Error ? refreshCause.message : 'Unable to refresh incident details.';
          setTransitionError(`${message}. ${refreshMessage}`);
        }
      }
    } finally {
      setTransitioning(false);
    }
  }

  function chooseStatus(status: IncidentStatusType) {
    setSelectedStatus(status);
    setReason('');
    setTransitionError(null);
  }

  function selectEvidence(eventId: string) {
    setHighlightedEventId(eventId);
    eventRefs.current[eventId]?.scrollIntoView({ behavior: 'smooth', block: 'center' });
  }

  if (loading) return <div className="content page-content"><LoadingState label="Loading incident details" /></div>;
  if (error || !incident) {
    return (
      <div className="content page-content">
        <Link className="back-link" to={`/incidents${search}`}>← Incidents</Link>
        <ErrorState
          message={error ?? 'The requested incident could not be found.'}
          onRetry={() => {
            setLoading(true);
            setReloadVersion((version) => version + 1);
          }}
        />
      </div>
    );
  }

  const orderedEvents: EventItem[] = [...incident.events].sort((a, b) => a.timestamp.localeCompare(b.timestamp));
  const availableTransitions = ALLOWED_TRANSITIONS[incident.status];
  const previousReports = incident.report
    ? incident.analysis_reports
      .filter((report) => report.generated_at !== incident.report?.generated_at)
      .sort((left, right) => right.generated_at.localeCompare(left.generated_at))
    : [];

  return (
    <div className="content page-content">
      <Link className="back-link" to={`/incidents${search}`}>← Incidents</Link>
      <div className="incident-detail-heading">
        <div>
          <div className="eyebrow">INCIDENT DETAILS</div>
          <h2 className="welcome">{incident.service}</h2>
          <p className="incident-id">{incident.incident_id}</p>
        </div>
        <IncidentStatus status={incident.status} />
      </div>
      <div className="incident-facts">
        <span>Started <Timestamp value={incident.started_at} /></span>
        {incident.acknowledged_at && <span>Acknowledged <Timestamp value={incident.acknowledged_at} /></span>}
        {incident.resolved_at && <span>Resolved <Timestamp value={incident.resolved_at} /></span>}
        {incident.reopened_at && <span>Reopened <Timestamp value={incident.reopened_at} /></span>}
        <span>{incident.events.length} events</span>
        <button className="action-button" disabled={analyzing || transitioning} onClick={analyzeIncident} type="button">
          {analyzing && <span aria-hidden="true" className="spinner" />}
          {analyzing ? 'Analyzing…' : 'Analyze with AI'}
        </button>
      </div>
      {analysisError && <p className="inline-error" role="alert">{analysisError}</p>}

      {availableTransitions.length > 0 && (
        <section aria-label="Incident actions" className="incident-actions">
          {availableTransitions.map((status) => (
            <button
              className="action-button"
              disabled={transitioning || analyzing}
              key={status}
              onClick={() => chooseStatus(status)}
              type="button"
            >
              {status === 'ACKNOWLEDGED' ? 'Acknowledge' : status === 'RESOLVED' ? 'Resolve' : 'Reopen'}
            </button>
          ))}
        </section>
      )}
      {selectedStatus && (
        <form className="panel transition-confirmation" onSubmit={(event) => void submitTransition(event)}>
          <h2>{selectedStatus === 'ACKNOWLEDGED' ? 'Acknowledge incident' : selectedStatus === 'RESOLVED' ? 'Resolve incident' : 'Reopen incident'}</h2>
          <label htmlFor="transition-reason">Reason (required)</label>
          <textarea
            id="transition-reason"
            maxLength={2000}
            onChange={(event) => setReason(event.target.value)}
            required
            value={reason}
          />
          {transitionError && <p className="inline-error" role="alert">{transitionError}</p>}
          <div className="transition-form-actions">
            <button className="action-button" disabled={transitioning || analyzing || !reason.trim()} type="submit">
              {transitioning && <span aria-hidden="true" className="spinner" />}
              {transitioning ? 'Saving…' : 'Confirm'}
            </button>
            <button
              className="secondary-button"
              disabled={transitioning || analyzing}
              onClick={() => { setSelectedStatus(null); setTransitionError(null); }}
              type="button"
            >
              Cancel
            </button>
          </div>
        </form>
      )}

      <ReportPanel
        highlightedEventId={highlightedEventId}
        onEvidenceSelect={selectEvidence}
        report={incident.report}
      />
      {incident.analysis_reports.length > 1 && previousReports.length > 0 && (
        <details className="panel previous-reports">
          <summary>Previous reports</summary>
          <ul>
            {previousReports.map((report) => (
              <li key={`${report.generated_at}-${report.summary}`}>
                <Timestamp value={report.generated_at} /> · {report.summary}
              </li>
            ))}
          </ul>
        </details>
      )}

      <section className="panel">
        <div className="panel-heading"><h2>Status history</h2></div>
        {incident.status_history.length === 0 ? (
          <p className="muted">No status changes recorded.</p>
        ) : (
          <ol className="status-history">
            {[...incident.status_history].sort((left, right) => right.changed_at.localeCompare(left.changed_at)).map((entry, index) => (
              <li key={`${entry.changed_at}-${entry.new_status}-${index}`}>
                <div className="status-history-transition">
                  {entry.previous_status === null
                    ? <span>Created</span>
                    : <IncidentStatus status={entry.previous_status} />}
                  <span aria-hidden="true">→</span>
                  <IncidentStatus status={entry.new_status} />
                  <Timestamp value={entry.changed_at} />
                </div>
                {entry.reason && <p>{entry.reason}</p>}
                <small>{entry.actor === 'system'
                  ? `Automatic (system${entry.new_status === 'REOPENED' ? ' · auto-reopened' : ''})`
                  : 'api'}</small>
              </li>
            ))}
          </ol>
        )}
      </section>

      <section className="panel">
        <div className="panel-heading"><h2>Event timeline</h2><span className="muted count-label">Chronological</span></div>
        <EventTimeline
          events={orderedEvents}
          eventRefs={eventRefs}
          highlightedEventId={highlightedEventId}
        />
      </section>
    </div>
  );
}