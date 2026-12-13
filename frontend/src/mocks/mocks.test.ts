// @vitest-environment jsdom
import eventData from './events.json';
import incidentData from './incidents.json';
import reportData from './reports.json';
import { describe, expect, it } from 'vitest';
import type { EventItem, RecommendationRisk, Report } from '../types';
import { mockApi } from './data';

const events = eventData as EventItem[];
interface IncidentFixture {
	incident_id: string;
	service: string;
	status: string;
	started_at: string;
	report_id: string | null;
	analysis_report_ids?: string[];
	event_ids: string[];
	status_history?: { actor: string }[];
}
const incidents = incidentData as IncidentFixture[];
const reports = reportData as Record<string, Report>;

describe('mock fixtures', () => {
	it('keeps event IDs unique and all incident event references valid', () => {
		const eventIds = events.map((event) => event.event_id);
		const eventIdSet = new Set(eventIds);

		expect(events.length).toBeGreaterThanOrEqual(40);
		expect(eventIdSet.size).toBe(eventIds.length);
		for (const incident of incidents) {
			for (const eventId of incident.event_ids) expect(eventIdSet.has(eventId)).toBe(true);
		}
	});

	it('keeps every report evidence reference inside its incident timeline', () => {
		for (const report of Object.values(reports)) {
			const incident = incidents.find((item) => item.incident_id === report.incident_id);
			expect(incident).toBeDefined();
			for (const cause of report.probable_causes) {
				for (const eventId of cause.evidence_event_ids) {
					expect(incident?.event_ids).toContain(eventId);
				}
			}
		}
	});

	it('starts each mock incident history with its nullable creation transition', async () => {
		const details = await Promise.all(
			incidents.map((incident) => mockApi.incident(incident.incident_id)),
		);
		for (const detail of details) {
			expect(detail.status_history[0]).toMatchObject({
				previous_status: null,
				new_status: 'ACTIVE',
				reason: null,
				actor: 'system',
			});
		}
	});

	it('covers UI severity, source, service, risk, and incident states', () => {
		expect(new Set(events.map((event) => event.severity))).toEqual(new Set(['INFO', 'LOW', 'MEDIUM', 'HIGH', 'CRITICAL']));
		expect(new Set(events.map((event) => event.source))).toEqual(new Set(['monitoring', 'security', 'application', 'deployment']));
		expect(new Set(events.map((event) => event.service)).size).toBeGreaterThanOrEqual(9);

		const risks = new Set<RecommendationRisk>(
			Object.values(reports).flatMap((report) => report.recommendations.map((recommendation) => recommendation.risk)),
		);
		expect(risks).toEqual(new Set(['LOW', 'MEDIUM', 'HIGH']));
		expect(incidents.length).toBeGreaterThanOrEqual(13);
		expect(new Set(incidents.map((incident) => incident.status))).toEqual(
			new Set(['ACTIVE', 'ACKNOWLEDGED', 'RESOLVED', 'REOPENED']),
		);
		expect(incidents.some((incident) => incident.report_id === null)).toBe(true);
		expect(incidents.some((incident) => incident.report_id !== null)).toBe(true);
		const reopened = incidents.find((incident) => incident.status_history?.some((entry) => entry.actor === 'system'));
		expect(reopened?.status).toBe('REOPENED');
		expect(reopened?.status_history).toHaveLength(3);
		expect(incidents.some((incident) => (incident.analysis_report_ids?.length ?? 0) > 1)).toBe(true);
		expect(incidents.some((incident) => incident.event_ids.length === 0)).toBe(true);
		expect(incidents.map((incident) => incident.started_at)).toEqual(
			[...incidents].map((incident) => incident.started_at).sort().reverse(),
		);
	});

	it('enforces lifecycle transitions and requires a reason in the mock API', async () => {
		await expect(mockApi.resolveIncident('INC-GATEWAY-ACTIVE-001', '  '))
			.rejects.toMatchObject({ status: 422 });
		await expect(mockApi.updateStatus('INC-GATEWAY-ACTIVE-001', 'REOPENED', 'Not allowed'))
			.rejects.toMatchObject({ status: 409, code: 'invalid_status_transition' });
		const updated = await mockApi.updateStatus('INC-GATEWAY-ACTIVE-001', 'ACKNOWLEDGED', 'Investigating');
		expect(updated.status).toBe('ACKNOWLEDGED');
	});

	it('filters and paginates mock incidents while retaining the filtered count', async () => {
		const response = await mockApi.listIncidents({ status: 'RESOLVED', limit: 1, offset: 1 });
		expect(response.count).toBe(5);
		expect(response.items).toHaveLength(1);
		expect(response.items[0].status).toBe('RESOLVED');
	});

	it('returns timeout and no-events errors from mock analysis', async () => {
		await expect(mockApi.analyze('INC-INVENTORY-ACTIVE-001'))
			.rejects.toMatchObject({ status: 504 });
		await expect(mockApi.analyze('INC-NO-EVENTS-001'))
			.rejects.toMatchObject({ status: 422, code: 'no_events' });
	});
});