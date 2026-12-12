import { useEffect, useRef, useState } from 'react';
import { Link, useLocation, useParams } from 'react-router-dom';
import { ErrorState, EventTimeline, IncidentStatus, LoadingState, Timestamp } from '../components/Shared';
import { ReportPanel } from '../components/ReportPanel';
import { ApiError, api } from '../services/api';
import type { EventItem, IncidentDetail as IncidentDetailType } from '../types';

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
  const [highlightedEventId, setHighlightedEventId] = useState<string | null>(null);
  const eventRefs = useRef<Record<string, HTMLElement | null>>({});

  useEffect(() => {
    let active = true;
    setLoading(true);
    setIncident(null);
    setError(null);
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
      if (cause instanceof ApiError && cause.status === 502) {
        setAnalysisError('AI analysis is temporarily unavailable. Your incident data is unchanged; please try again later.');
      } else {
        setAnalysisError(cause instanceof Error ? cause.message : 'Analysis could not be completed.');
      }
    } finally {
      setAnalyzing(false);
      onAnalysisChange(false);
    }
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
        <span>{incident.events.length} events</span>
        <button className="action-button" disabled={analyzing} onClick={analyzeIncident} type="button">
          {analyzing && <span aria-hidden="true" className="spinner" />}
          {analyzing ? 'Analyzing…' : 'Analyze with AI'}
        </button>
      </div>
      {analysisError && <p className="inline-error" role="alert">{analysisError}</p>}

      <ReportPanel
        highlightedEventId={highlightedEventId}
        onEvidenceSelect={selectEvidence}
        report={incident.report}
      />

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