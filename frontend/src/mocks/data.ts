import eventData from './events.json';
import incidentData from './incidents.json';
import reportData from './reports.json';
import type { ApiCollection, EventItem, HealthResponse, Incident, IncidentDetail, Report } from '../types';
import { ApiError } from '../services/api';

interface IncidentMetadata {
	incident_id: string;
	service: string;
	status: Incident['status'];
	started_at: string;
	report_id: string | null;
	event_ids: string[];
}

const mockEvents = eventData as EventItem[];
const reports = reportData as Record<string, Report>;
const eventIdsByIncident: Record<string, string[]> = {};
let incidents: Incident[] = (incidentData as IncidentMetadata[]).map((metadata) => {
	eventIdsByIncident[metadata.incident_id] = [...metadata.event_ids];
	return {
		incident_id: metadata.incident_id,
		service: metadata.service,
		status: metadata.status,
		started_at: metadata.started_at,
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
				status: 'active',
				started_at: new Date(nextLiveEventAt).toISOString(),
				report: null,
			});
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
	if (!incident) throw new ApiError(404, 'incident_not_found', 'Incident not found.');
	return incident;
}

function makeIncidentDetail(incident: Incident): IncidentDetail {
	const eventIds = eventIdsByIncident[incident.incident_id] ?? [];
	return {
		...incident,
		events: mockEvents.filter((event) => eventIds.includes(event.event_id)),
	};
}

export const mockApi = {
	async health(): Promise<HealthResponse> {
		await waitForMockResponse();
		return { status: 'ok', service: 'backend' };
	},

	async events(limit: number): Promise<ApiCollection<EventItem>> {
		await waitForMockResponse(true);
		if (getMockScenario() === 'empty') return emptyCollection();
		const sortedEvents = [...mockEvents].sort((left, right) => right.timestamp.localeCompare(left.timestamp));
		return { items: sortedEvents.slice(0, limit), count: mockEvents.length };
	},

	async incidents(): Promise<ApiCollection<Incident>> {
		await waitForMockResponse(true);
		if (getMockScenario() === 'empty') return emptyCollection();
		const sortedIncidents = [...incidents].sort((left, right) => right.started_at.localeCompare(left.started_at));
		return { items: sortedIncidents, count: sortedIncidents.length };
	},

	async incident(id: string): Promise<IncidentDetail> {
		await waitForMockResponse();
		if (getMockScenario() === 'empty') {
			throw new ApiError(404, 'incident_not_found', 'No incidents are available in the empty mock scenario.');
		}
		return makeIncidentDetail(findIncident(id));
	},

	async analyze(id: string): Promise<Report> {
		const scenario = getMockScenario();
		if (scenario === 'slow') await waitForMockResponse();
		else if (scenario !== 'down') await delay(randomBetween(300, 800));
		else await waitForMockResponse();

		if (scenario === 'empty') {
			throw new ApiError(404, 'incident_not_found', 'No incidents are available in the empty mock scenario.');
		}
		if (id === 'INC-REPORT-UNAVAILABLE-001') {
			throw new ApiError(502, 'ai_unavailable', 'AI analysis is temporarily unavailable. Please try again later.');
		}
		if (id === 'INC-ANALYTICS-ACTIVE-001') {
			throw new ApiError(422, 'analysis_not_available', 'This incident does not have enough event data to analyze.');
		}
		if (id === 'INC-GATEWAY-ACTIVE-001' && gatewayAnalyzeAttempts++ === 0) {
			throw new ApiError(502, 'ai_unavailable', 'AI analysis is temporarily unavailable. Please try again later.');
		}

		if (scenario !== 'slow' && id === 'INC-IDENTITY-001') await delay(1200);
		if (scenario !== 'slow' && id === 'INC-INVENTORY-ACTIVE-001') await delay(5500);

		const incident = findIncident(id);
		const report = reports[id];
		if (!report) {
			throw new ApiError(422, 'analysis_not_available', 'This mock incident does not have an analysis response.');
		}
		incidents = incidents.map((item) => item.incident_id === id ? { ...item, report } : item);
		return report;
	},
};