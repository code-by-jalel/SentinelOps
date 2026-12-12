import eventData from './events.json';
import incidentData from './incidents.json';
import reportData from './reports.json';
import { describe, expect, it } from 'vitest';
import type { EventItem, RecommendationRisk, Report } from '../types';

const events = eventData as EventItem[];
const incidents = incidentData;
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
		for (const [incidentId, report] of Object.entries(reports)) {
			const incident = incidents.find((item) => item.incident_id === incidentId);
			expect(incident).toBeDefined();
			for (const cause of report.probable_causes) {
				for (const eventId of cause.evidence_event_ids) {
					expect(incident?.event_ids).toContain(eventId);
				}
			}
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
		expect(incidents.length).toBeGreaterThanOrEqual(11);
		expect(new Set(incidents.map((incident) => incident.status))).toEqual(new Set(['active', 'resolved']));
		expect(incidents.some((incident) => incident.report_id === null)).toBe(true);
		expect(incidents.some((incident) => incident.report_id !== null)).toBe(true);
		expect(incidents.map((incident) => incident.started_at)).toEqual(
			[...incidents].map((incident) => incident.started_at).sort().reverse(),
		);
	});
});