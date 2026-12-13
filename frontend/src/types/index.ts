export type EventSource = 'monitoring' | 'security' | 'application' | 'deployment';
export type EventSeverity = 'INFO' | 'LOW' | 'MEDIUM' | 'HIGH' | 'CRITICAL';
export type RecommendationRisk = 'LOW' | 'MEDIUM' | 'HIGH';
export type IncidentStatus = 'ACTIVE' | 'ACKNOWLEDGED' | 'RESOLVED' | 'REOPENED';

export const ALLOWED_TRANSITIONS: Record<IncidentStatus, readonly IncidentStatus[]> = {
	ACTIVE: ['ACKNOWLEDGED', 'RESOLVED'],
	ACKNOWLEDGED: ['RESOLVED'],
	RESOLVED: ['REOPENED'],
	REOPENED: ['ACKNOWLEDGED', 'RESOLVED'],
};

export function isOpen(status: IncidentStatus): boolean {
	return status === 'ACTIVE' || status === 'ACKNOWLEDGED' || status === 'REOPENED';
}

export interface EventItem {
	event_id: string;
	schema_version: '1.0';
	source: EventSource;
	event_type: string;
	service: string;
	severity: EventSeverity;
	timestamp: string;
	message: string;
	attributes?: Record<string, unknown> | null;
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

export type AnalysisReport = Report;

export interface StatusHistoryEntry {
	previous_status: IncidentStatus | null;
	new_status: IncidentStatus;
	changed_at: string;
	reason: string | null;
	actor: 'api' | 'system';
}

export interface Incident {
	incident_id: string;
	service: string;
	status: IncidentStatus;
	started_at: string;
	updated_at: string;
	acknowledged_at: string | null;
	resolved_at: string | null;
	reopened_at: string | null;
	report: Report | null;
}

export interface IncidentDetail extends Incident {
	events: EventItem[];
	status_history: StatusHistoryEntry[];
	analysis_reports: AnalysisReport[];
}

export interface ApiCollection<T> {
	items: T[];
	count: number;
}

export interface HealthResponse {
	status: string;
	service?: string;
	database?: string;
}

export interface IncidentFilters {
	status?: IncidentStatus;
	service?: string;
	severity?: EventSeverity;
	limit?: number;
	offset?: number;
}
