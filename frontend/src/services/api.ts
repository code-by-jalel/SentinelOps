import type {
	ApiCollection,
	EventItem,
	HealthResponse,
	Incident,
	IncidentDetail,
	Report,
} from '../types';
import { mockApi } from '../mocks/data';

const API_BASE = (import.meta.env.VITE_API_BASE_URL || 'http://localhost:8000/api/v1').replace(/\/$/, '');

export function areMocksEnabled(): boolean {
	return import.meta.env.VITE_USE_MOCKS === 'true'
		|| new URLSearchParams(window.location.search).has('mock');
}

interface ApiErrorEnvelope {
	detail?: {
		error?: {
			code?: string;
			message?: string;
		};
	};
}

export class ApiError extends Error {
	readonly code: string;
	readonly status: number;

	constructor(status: number, code: string, message: string) {
		super(message);
		this.name = 'ApiError';
		this.status = status;
		this.code = code;
	}
}

async function request<T>(path: string, init?: RequestInit, timeoutMs = 5000): Promise<T> {
	let response: Response;

	try {
		response = await fetch(`${API_BASE}${path}`, {
			...init,
			headers: { 'Content-Type': 'application/json', ...init?.headers },
			signal: AbortSignal.timeout(timeoutMs),
		});
	} catch (error) {
		const message = error instanceof Error ? error.message : 'The backend could not be reached.';
		throw new ApiError(0, 'NETWORK_ERROR', message);
	}

	if (!response.ok) {
		const body: unknown = await response.json().catch(() => null);
		const envelope = body as ApiErrorEnvelope | null;
		const apiError = envelope?.detail?.error;
		throw new ApiError(
			response.status,
			apiError?.code ?? `HTTP_${response.status}`,
			apiError?.message ?? `The request failed with status ${response.status}.`,
		);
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
	incidents: () => areMocksEnabled()
		? mockApi.incidents()
		: request<ApiCollection<Incident>>('/incidents'),
	incident: (id: string) => areMocksEnabled()
		? mockApi.incident(id)
		: request<IncidentDetail>(`/incidents/${encodeURIComponent(id)}`),
	analyze: (id: string) => areMocksEnabled()
		? mockApi.analyze(id)
		: request<Report>(`/incidents/${encodeURIComponent(id)}/analyze`, { method: 'POST' }, 30_000),
};
