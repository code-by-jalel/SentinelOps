import eventData from './events.json';
import incidentData from './incidents.json';
import reportData from './reports.json';
import {
	ALLOWED_TRANSITIONS,
	type ApiCollection,
	type AnalysisReport,
	type EventItem,
	type HealthResponse,
	type Incident,
	type IncidentDetail,
	type IncidentFilters,
	type IncidentStatus,
	type Report,
	type StatusHistoryEntry,
} from '../types';
import { ApiError } from '../services/api';

interface IncidentMetadata {
	incident_id: string;
	service: string;
	status: Incident['status'];
	started_at: string;
	updated_at?: string;
	acknowledged_at?: string | null;
	resolved_at?: string | null;
	reopened_at?: string | null;
	report_id: string | null;
	analysis_report_ids?: string[];
	event_ids: string[];
	status_history?: StatusHistoryEntry[];
}

const mockEvents = eventData as EventItem[];
const reports = reportData as Record<string, Report>;
const eventIdsByIncident: Record<string, string[]> = {};
const analysisReportsByIncident: Record<string, AnalysisReport[]> = {};
const statusHistoryByIncident: Record<string, StatusHistoryEntry[]> = {};
let incidents: Incident[] = (incidentData as IncidentMetadata[]).map((metadata) => {
	eventIdsByIncident[metadata.incident_id] = [...metadata.event_ids];
	const fixtureHistory = metadata.status_history ?? [];
	const creationEntry: StatusHistoryEntry = {
		previous_status: null,
		new_status: 'ACTIVE',
		changed_at: metadata.started_at,
		reason: null,
		actor: 'system',
	};
	statusHistoryByIncident[metadata.incident_id] = fixtureHistory[0]?.previous_status === null
		? fixtureHistory
		: [creationEntry, ...fixtureHistory];
	const updatedAt = metadata.updated_at ?? metadata.started_at;
	const reportIds = metadata.analysis_report_ids
		?? (metadata.report_id ? [metadata.report_id] : []);
	analysisReportsByIncident[metadata.incident_id] = reportIds
		.map((reportId) => reports[reportId])
		.filter((report): report is Report => report !== undefined);
	return {
		incident_id: metadata.incident_id,
		service: metadata.service,
		status: metadata.status,
		started_at: metadata.started_at,
		updated_at: updatedAt,
		acknowledged_at: metadata.acknowledged_at
			?? (metadata.status === 'ACKNOWLEDGED' ? updatedAt : null),
		resolved_at: metadata.resolved_at
			?? (metadata.status === 'RESOLVED' ? updatedAt : null),
		reopened_at: metadata.reopened_at ?? null,
		report: metadata.report_id ? reports[metadata.report_id] : null,
	};
});

let gatewayAnalyzeAttempts = 0;
let liveEventCount = 0;
let nextLiveEventAt = 0;

function getMockScenario(): string | null {
	return new URLSearchParams(window.location.search).get('mock');
}

function delay(milliseconds: number): Promise<void> {
	return new Promise((resolve) => window.setTimeout(resolve, milliseconds));
}

function randomBetween(minimum: number, maximum: number): number {
	return minimum + Math.floor(Math.random() * (maximum - minimum + 1));
}

function maybeAddLiveData(): void {
	if (getMockScenario() !== 'live') return;
	const now = Date.now();
	if (nextLiveEventAt === 0) nextLiveEventAt = now + 20_000;

	while (now >= nextLiveEventAt) {
		liveEventCount += 1;
		const eventId = `EVT-LIVE-${String(liveEventCount).padStart(3, '0')}`;
		const service = ['payment-service', 'search-service', 'notification-service', 'gateway-service'][
			(liveEventCount - 1) % 4
		];
		mockEvents.unshift({
			event_id: eventId,
			schema_version: '1.0',
			source: liveEventCount % 2 === 0 ? 'monitoring' : 'application',
			event_type: liveEventCount % 2 === 0 ? 'HIGH_LATENCY' : 'CPU_SPIKE',
			service,
			severity: liveEventCount % 3 === 0 ? 'HIGH' : 'MEDIUM',
			timestamp: new Date(nextLiveEventAt).toISOString(),
			message: `Live mock signal ${liveEventCount} for ${service}`,
			attributes: { sample: liveEventCount, live: true },
			environment: 'production',
		});

		if (liveEventCount % 3 === 0) {
			const incidentId = `INC-LIVE-${String(liveEventCount / 3).padStart(3, '0')}`;
			eventIdsByIncident[incidentId] = [eventId];
			incidents.unshift({
				incident_id: incidentId,
				service,
				status: 'ACTIVE',
				started_at: new Date(nextLiveEventAt).toISOString(),
				updated_at: new Date(nextLiveEventAt).toISOString(),
				acknowledged_at: null,
				resolved_at: null,
				reopened_at: null,
				report: null,
			});
			statusHistoryByIncident[incidentId] = [{
				previous_status: null,
				new_status: 'ACTIVE',
				changed_at: new Date(nextLiveEventAt).toISOString(),
				reason: null,
				actor: 'system',
			}];
			analysisReportsByIncident[incidentId] = [];
		}
		nextLiveEventAt += 20_000;
	}
}

async function waitForMockResponse(listCall = false): Promise<void> {
	const scenario = getMockScenario();
	if (scenario === 'down') {
		throw new ApiError(0, 'NETWORK_ERROR', 'The mock backend is unavailable.');
	}
	await delay(scenario === 'slow' ? randomBetween(3000, 5000) : randomBetween(300, 800));
	if (scenario === 'flaky' && listCall && Math.random() < 0.25) {
		throw new ApiError(0, 'NETWORK_ERROR', 'The mock request failed. Please retry.');
	}
	maybeAddLiveData();
}

function emptyCollection<T>(): ApiCollection<T> {
	return { items: [], count: 0 };
}

function findIncident(id: string): Incident {
	const incident = incidents.find((item) => item.incident_id === id);
	if (!incident) throw new ApiError(404, 'not_found', 'Incident not found.');
	return incident;
}

function makeIncidentDetail(incident: Incident): IncidentDetail {
	const eventIds = eventIdsByIncident[incident.incident_id] ?? [];
	return {
		...incident,
		events: mockEvents.filter((event) => eventIds.includes(event.event_id)),
		status_history: statusHistoryByIncident[incident.incident_id] ?? [],
		analysis_reports: analysisReportsByIncident[incident.incident_id] ?? [],
	};
}

function validateReason(reason: string): string {
	const trimmed = reason.trim();
	if (!trimmed) {
		throw new ApiError(422, 'validation_error', 'reason must contain non-whitespace characters');
	}
	return trimmed;
}

function transitionIncident(id: string, status: IncidentStatus, reason: string): IncidentDetail {
	const trimmedReason = validateReason(reason);
	if (getMockScenario() === 'empty') {
		throw new ApiError(404, 'not_found', 'Incident not found.');
	}
	const current = findIncident(id);
	if (!ALLOWED_TRANSITIONS[current.status].includes(status)) {
		throw new ApiError(409, 'invalid_status_transition', `Transition from ${current.status} to ${status} is not allowed`);
	}

	const changedAt = new Date().toISOString();
	const updated: Incident = {
		...current,
		status,
		updated_at: changedAt,
		...(status === 'ACKNOWLEDGED' ? { acknowledged_at: changedAt } : {}),
		...(status === 'RESOLVED' ? { resolved_at: changedAt } : {}),
		...(status === 'REOPENED'
			? { acknowledged_at: null, resolved_at: null, reopened_at: changedAt }
			: {}),
	};
	incidents = incidents.map((incident) => incident.incident_id === id ? updated : incident);
	statusHistoryByIncident[id] = [
		...(statusHistoryByIncident[id] ?? []),
		{
			previous_status: current.status,
			new_status: status,
			changed_at: changedAt,
			reason: trimmedReason,
			actor: 'api',
		},
	];
	return makeIncidentDetail(updated);
}

export const mockApi = {
	async health(): Promise<HealthResponse> {
		await waitForMockResponse();
		return { status: 'ok', service: 'backend', database: 'ok' };
	},

	async events(limit: number): Promise<ApiCollection<EventItem>> {
		await waitForMockResponse(true);
		if (getMockScenario() === 'empty') return emptyCollection();
		const sortedEvents = [...mockEvents].sort((left, right) => right.timestamp.localeCompare(left.timestamp));
		return { items: sortedEvents.slice(0, limit), count: mockEvents.length };
	},

	async listIncidents(filters: IncidentFilters = {}): Promise<ApiCollection<Incident>> {
		await waitForMockResponse(true);
		if (getMockScenario() === 'empty') return emptyCollection();
		const filteredIncidents = incidents.filter((incident) => {
			if (filters.status && incident.status !== filters.status) return false;
			if (filters.service && incident.service !== filters.service) return false;
			if (filters.severity) {
				const eventIds = eventIdsByIncident[incident.incident_id] ?? [];
				if (!mockEvents.some((event) => eventIds.includes(event.event_id) && event.severity === filters.severity)) {
					return false;
				}
			}
			return true;
		});
		const sortedIncidents = [...filteredIncidents].sort((left, right) => (
			right.started_at.localeCompare(left.started_at) || left.incident_id.localeCompare(right.incident_id)
		));
		const limit = filters.limit ?? 100;
		const offset = filters.offset ?? 0;
		return {
			items: sortedIncidents.slice(offset, offset + limit),
			count: sortedIncidents.length,
		};
	},

	async incident(id: string): Promise<IncidentDetail> {
		await waitForMockResponse();
		if (getMockScenario() === 'empty') {
			throw new ApiError(404, 'not_found', 'No incidents are available in the empty mock scenario.');
		}
		return makeIncidentDetail(findIncident(id));
	},

	async updateStatus(id: string, status: IncidentStatus, reason: string): Promise<IncidentDetail> {
		await waitForMockResponse();
		return transitionIncident(id, status, reason);
	},

	async resolveIncident(id: string, reason: string): Promise<IncidentDetail> {
		await waitForMockResponse();
		return transitionIncident(id, 'RESOLVED', reason);
	},

	async reopenIncident(id: string, reason: string): Promise<IncidentDetail> {
		await waitForMockResponse();
		return transitionIncident(id, 'REOPENED', reason);
	},

	async analyze(id: string): Promise<Report> {
		const scenario = getMockScenario();
		if (scenario === 'slow') await waitForMockResponse();
		else if (scenario !== 'down') await delay(randomBetween(300, 800));
		else await waitForMockResponse();

		if (scenario === 'empty') {
			throw new ApiError(404, 'not_found', 'No incidents are available in the empty mock scenario.');
		}
		if (id === 'INC-REPORT-UNAVAILABLE-001') {
			throw new ApiError(502, 'ai_unavailable', 'AI analysis is temporarily unavailable. Please try again later.');
		}
		if (id === 'INC-NO-EVENTS-001') {
			throw new ApiError(422, 'no_events', 'Incident has no associated events.');
		}
		if (id === 'INC-INVENTORY-ACTIVE-001') {
			throw new ApiError(504, 'ai_engine_timeout', 'AI analysis service timed out.');
		}
		if (id === 'INC-GATEWAY-ACTIVE-001' && gatewayAnalyzeAttempts++ === 0) {
			throw new ApiError(502, 'ai_unavailable', 'AI analysis is temporarily unavailable. Please try again later.');
		}

		if (scenario !== 'slow' && id === 'INC-IDENTITY-001') await delay(1200);

		const incident = findIncident(id);
		const report = reports[id];
		if (!report) {
			throw new ApiError(422, 'analysis_not_available', 'This mock incident does not have an analysis response.');
		}
		const generatedReport = { ...report, generated_at: new Date().toISOString() };
		analysisReportsByIncident[id] = [
			...(analysisReportsByIncident[id] ?? []),
			generatedReport,
		];
		incidents = incidents.map((item) => item.incident_id === id ? { ...item, report: generatedReport } : item);
		return generatedReport;
	},
};