import type { EventItem, Incident } from '../types';
import { isOpen } from '../types';
import { IncidentStatus } from '../components/Shared';
interface DashboardProps {
	events: EventItem[];
	incidents: Incident[];
	onSelect: (id: string) => void;
}

export function Dashboard({ events, incidents, onSelect }: DashboardProps) {
	const openIncidents = incidents.filter((incident) => isOpen(incident.status));
	const services = new Set(events.map((event) => event.service));

	return (
		<>
			<section className="metrics" aria-label="Operations metrics">
				<article>
					<span>Received events</span>
					<strong>{events.length}</strong>
				</article>
				<article>
					<span>Active incidents</span>
					<strong>{openIncidents.length}</strong>
				</article>
				<article>
					<span>Services observed</span>
					<strong>{services.size}</strong>
				</article>
			</section>

			<section className="panel">
				<h2>Recent incidents</h2>
				{incidents.length === 0 ? (
					<p className="muted">No incidents received yet. High and critical events open an incident.</p>
				) : (
					<div className="rows">
						{incidents.map((incident) => (
							<button
								className="row"
								key={incident.incident_id}
								onClick={() => onSelect(incident.incident_id)}
								type="button"
							>
								<span>
									<b>{incident.service}</b>
									<small>{incident.incident_id} · {new Date(incident.started_at).toLocaleString()}</small>
								</span>
								<IncidentStatus status={incident.status} />
								<span>{incident.report?.summary ?? 'Analysis not run'}</span>
							</button>
						))}
					</div>
				)}
			</section>

			<section className="panel">
				<h2>Recent events</h2>
				{events.length === 0 ? (
					<p className="muted">Waiting for events from monitoring and security modules.</p>
				) : (
					<div className="rows">
						{events.slice(0, 12).map((event) => (
							<div className="row event" key={event.event_id}>
								<span>
									<b>{event.event_type}</b>
									<small>{event.service} · {new Date(event.timestamp).toLocaleString()}</small>
								</span>
								<span className={`severity ${event.severity.toLowerCase()}`}>{event.severity}</span>
								<span>{event.message}</span>
							</div>
						))}
					</div>
				)}
			</section>
		</>
	);
}
