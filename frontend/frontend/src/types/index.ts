export type EventSource = 'monitoring' | 'security' | 'application' | 'deployment';
export type EventSeverity = 'INFO' | 'LOW' | 'MEDIUM' | 'HIGH' | 'CRITICAL';
export type RecommendationRisk = 'LOW' | 'MEDIUM' | 'HIGH';

export interface EventItem {
	event_id: string;
	schema_version: '1.0';
	source: EventSource;
	event_type: string;
	service: string;
	severity: EventSeverity;
	timestamp: string;
	message: string;
	attributes?: Record<string, unknown>;
	environment?: string;
	host?: string;
	trace_id?: string;
}

export interface ProbableCause {
	cause: string;
	confidence: number;
	evidence_event_ids: string[];
}

export interface Recommendation {
	action: string;
	reason: string;
	risk: RecommendationRisk;
}

export interface Report {
	incident_id: string;
	summary: string;
	probable_causes: ProbableCause[];
	recommendations: Recommendation[];
	limitations: string[];
	generated_at: string;
}

export interface Incident {
	incident_id: string;
	service: string;
	status: 'active' | 'resolved';
	started_at: string;
	report: Report | null;
}

export interface IncidentDetail extends Incident {
	events: EventItem[];
}

export interface ApiCollection<T> {
	items: T[];
	count: number;
}

export interface HealthResponse {
	status: string;
	service?: string;
}
