import type { EventItem, Incident } from '../types';
const API_BASE = (import.meta.env.VITE_API_BASE_URL || 'http://localhost:8000/api/v1').replace(/\/$/, '');
async function get<T>(path: string): Promise<T> { const response = await fetch(`${API_BASE}${path}`, {signal:AbortSignal.timeout(5000)}); if (!response.ok) throw new Error(`Backend returned ${response.status}`); return response.json(); }
export const api = { health: () => get<{status:string}>('/health'), events: () => get<{items:EventItem[]}>('/events'), incidents: () => get<{items:Incident[]}>('/incidents'), incident: (id:string) => get<Incident & {events:EventItem[]}>('/incidents/'+encodeURIComponent(id)) };
