import type { ReactNode } from 'react';
import { EmptyState, ErrorState, LoadingState, Timestamp, type DataPageProps } from '../components/Shared';
import { isOpen } from '../types';

export function Services({ events, incidents, loading, error, onRetry }: DataPageProps) {
  if (loading) return <PageFrame><LoadingState label="Loading services" /></PageFrame>;
  if (error) return <PageFrame><ErrorState message={error} onRetry={onRetry} /></PageFrame>;

  const services = [...new Set(events.map((event) => event.service))].sort();
  const activeServices = new Set(incidents
    .filter((incident) => isOpen(incident.status))
    .map((incident) => incident.service));

  return (
    <PageFrame>
      <div className="eyebrow">SERVICE INVENTORY</div>
      <h2 className="welcome">Services</h2>
      <p className="muted">Service health is derived from open incidents and observed events.</p>
      <section className="panel">
        <div className="panel-heading"><h2>Observed services</h2><span className="muted count-label">{services.length} total</span></div>
        {services.length === 0 ? (
          <EmptyState title="No services observed" message="Services appear here after their first event is received." />
        ) : (
          <div className="service-grid">
            {services.map((service) => {
              const serviceEvents = events.filter((event) => event.service === service);
              const lastEvent = serviceEvents.reduce<string | null>((latest, event) => (
                latest === null || event.timestamp > latest ? event.timestamp : latest
              ), null);
              const degraded = activeServices.has(service);

              return (
                <article className="service-row" key={service}>
                  <div><h3>{service}</h3><span className={`service-status ${degraded ? 'degraded' : 'healthy'}`}>{degraded ? 'Degraded' : 'Healthy'}</span></div>
                  <span>{serviceEvents.length} events</span>
                  <span className="service-last-event">Last event: {lastEvent ? <Timestamp value={lastEvent} /> : 'No events'}</span>
                </article>
              );
            })}
          </div>
        )}
      </section>
    </PageFrame>
  );
}

function PageFrame({ children }: { children: ReactNode }) {
  return <div className="content page-content">{children}</div>;
}