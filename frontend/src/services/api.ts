import type {
	ApiCollection,
	EventItem,
	HealthResponse,
	IncidentFilters,
	Incident,
	IncidentDetail,
	IncidentStatus,
	Report,
} from '../types';
import { mockApi } from '../mocks/data';

const API_BASE = (import.meta.env.VITE_API_BASE_URL || 'http://localhost:8000/api/v1').replace(/\/$/, '');

export function areMocksEnabled(): boolean {
	return import.meta.env.VITE_USE_MOCKS === 'true'
		|| new URLSearchParams(window.location.search).has('mock');
}

export class ApiError extends Error {
	readonly code: string;
	readonly status: number;

	constructor(status: number, code: string, message: string) {
		super(friendlyMessage(status, code, message));
		this.name = 'ApiError';
		this.status = status;
		this.code = code;
	}
}

function friendlyMessage(status: number, code: string, message: string): string {
	if (code === 'invalid_status_transition') return 'The incident changed in the meantime - refreshed';
	if (code === 'database_unavailable') return 'The database is unavailable.';
	if (code === 'duplicate_event') return 'This event was already received.';
	if (status === 504 || code === 'ai_engine_timeout') return 'The AI engine took too long (5 s limit), try again';
	if (status === 502) return 'The AI engine is unavailable. Try again later.';
	return message;
}

function isRecord(value: unknown): value is Record<string, unknown> {
	return typeof value === 'object' && value !== null;
}

function parseApiError(status: number, body: unknown): ApiError {
	const detail = isRecord(body) ? body.detail : undefined;
	if (isRecord(detail)) {
		const error = detail.error;
		if (isRecord(error)) {
			return new ApiError(
				status,
				typeof error.code === 'string' ? error.code : `HTTP_${status}`,
				typeof error.message === 'string' ? error.message : `The request failed with status ${status}.`,
			);
		}
	}
	if (Array.isArray(detail)) {
		const firstError = detail.find(isRecord);
		const message = firstError && typeof firstError.msg === 'string'
			? firstError.msg
			: `The request failed with status ${status}.`;
		return new ApiError(status, 'validation_error', message);
	}
	return new ApiError(status, `HTTP_${status}`, `The request failed with status ${status}.`);
}

async function request<T>(path: string, init?: RequestInit, timeoutMs = 5000): Promise<T> {
	let response: Response;

	try {
		response = await fetch(`${API_BASE}${path}`, {
			...init,
			headers: { 'Content-Type': 'application/json' },
			signal: AbortSignal.timeout(timeoutMs),
		});
	} catch (error) {
		const message = error instanceof Error ? error.message : 'The backend could not be reached.';
		throw new ApiError(0, 'NETWORK_ERROR', message);
	}

	if (!response.ok) {
		const body: unknown = await response.json().catch(() => null);
		throw parseApiError(response.status, body);
	}

	return response.json() as Promise<T>;
}

export const api = {
	health: () => areMocksEnabled()
		? mockApi.health()
		: request<HealthResponse>('/health'),
	events: (limit = 100) => areMocksEnabled()
		? mockApi.events(limit)
		: request<ApiCollection<EventItem>>(`/events?limit=${limit}`),
	listIncidents: (filters: IncidentFilters = {}) => {
		const params = new URLSearchParams();
		params.set('limit', String(filters.limit ?? 100));
		params.set('offset', String(filters.offset ?? 0));
		if (filters.status) params.set('status', filters.status);
		if (filters.service) params.set('service', filters.service);
		if (filters.severity) params.set('severity', filters.severity);
		return areMocksEnabled()
			? mockApi.listIncidents(filters)
			: request<ApiCollection<Incident>>(`/incidents?${params.toString()}`);
	},
	incident: (id: string) => areMocksEnabled()
		? mockApi.incident(id)
		: request<IncidentDetail>(`/incidents/${encodeURIComponent(id)}`),
	updateStatus: (id: string, status: IncidentStatus, reason: string) => areMocksEnabled()
		? mockApi.updateStatus(id, status, reason)
		: request<IncidentDetail>(`/incidents/${encodeURIComponent(id)}/status`, {
			method: 'PATCH',
			body: JSON.stringify({ status, reason }),
		}, 10_000),
	resolveIncident: (id: string, reason: string) => areMocksEnabled()
		? mockApi.resolveIncident(id, reason)
		: request<IncidentDetail>(`/incidents/${encodeURIComponent(id)}/resolve`, {
			method: 'POST',
			body: JSON.stringify({ reason }),
		}, 10_000),
	reopenIncident: (id: string, reason: string) => areMocksEnabled()
		? mockApi.reopenIncident(id, reason)
		: request<IncidentDetail>(`/incidents/${encodeURIComponent(id)}/reopen`, {
			method: 'POST',
			body: JSON.stringify({ reason }),
		}, 10_000),
	analyze: (id: string) => areMocksEnabled()
		? mockApi.analyze(id)
		: request<Report>(`/incidents/${encodeURIComponent(id)}/analyze`, { method: 'POST' }, 15_000),
};
