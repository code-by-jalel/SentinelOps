// @vitest-environment jsdom
import { cleanup, fireEvent, render, screen } from '@testing-library/react';
import { afterEach, describe, expect, it, vi } from 'vitest';
import { MemoryRouter, Route, Routes } from 'react-router-dom';
import { Security } from './Security';
import { IncidentDetails } from './IncidentDetails';
import { Overview } from './Overview';
import App from '../App';
import { ApiError, api } from '../services/api';
import { mockApi } from '../mocks/data';
import type { DataPageProps } from '../components/Shared';
import type { IncidentDetail } from '../types';

afterEach(() => {
  cleanup();
  window.history.replaceState({}, '', '/');
  vi.restoreAllMocks();
  vi.unstubAllGlobals();
});

async function loadPageProps(): Promise<DataPageProps> {
  const [eventResponse, incidentResponse] = await Promise.all([
    mockApi.events(100),
    mockApi.incidents(),
  ]);

  return {
    events: eventResponse.items,
    incidents: incidentResponse.items,
    loading: false,
    error: null,
    onRetry: vi.fn(),
    onRefresh: vi.fn(),
  };
}

async function renderIncidentDetail(detail: IncidentDetail) {
  vi.spyOn(api, 'incident').mockResolvedValue(detail);

  render(
    <MemoryRouter initialEntries={[`/incidents/${detail.incident_id}`]}>
      <Routes>
        <Route
          element={<IncidentDetails onAnalysisChange={vi.fn()} onRefresh={vi.fn()} />}
          path="/incidents/:id"
        />
      </Routes>
    </MemoryRouter>,
  );
}

describe('overview', () => {
  it('renders metrics and recent mock incidents', async () => {
    const props = await loadPageProps();
    render(<MemoryRouter><Overview {...props} /></MemoryRouter>);

    expect(screen.getByRole('heading', { name: 'System health at a glance' })).toBeTruthy();
    expect(screen.getByText('High / critical events')).toBeTruthy();
    expect(screen.getByText('INC-PAYMENT-001')).toBeTruthy();
  });
});

describe('mock navigation', () => {
  it('keeps query-enabled mock data when navigating to recommendations', async () => {
    window.history.replaceState({}, '', '/?mock=1');
    render(<App />);

    fireEvent.click(screen.getByRole('link', { name: 'Recommendations' }));

    expect(window.location.search).toBe('?mock=1');
    expect(await screen.findByText('INC-PAYMENT-001')).toBeTruthy();
  });
});

describe('incident details', () => {
  it('renders the report and report evidence for an analyzed incident', async () => {
    const detail = await mockApi.incident('INC-PAYMENT-001');
    await renderIncidentDetail(detail);

    expect(await screen.findByText(/Payment requests degraded after a deployment/)).toBeTruthy();
    expect(screen.getAllByRole('button', { name: 'EVT-CPU-001' }).length).toBeGreaterThan(0);
  });

  it('renders the no-report state for an unanalyzed incident', async () => {
    const detail = await mockApi.incident('INC-IDENTITY-001');
    await renderIncidentDetail(detail);

    expect(await screen.findByText('Analysis not available')).toBeTruthy();
    expect(screen.getByRole('button', { name: 'Analyze with AI' })).toBeTruthy();
  });
});

describe('security', () => {
  it('renders security events from the mock event stream', async () => {
    const props = await loadPageProps();
    render(<Security {...props} />);

    expect(screen.getByRole('heading', { name: 'Security events' })).toBeTruthy();
    expect(screen.getAllByText('FAILED_LOGIN_BURST')).toHaveLength(2);
  });
});

describe('API errors', () => {
  it('parses the standard error envelope into a typed ApiError', async () => {
    vi.stubGlobal('fetch', vi.fn().mockResolvedValue({
      ok: false,
      status: 502,
      json: async () => ({ detail: { error: { code: 'ai_unavailable', message: 'AI service unavailable' } } }),
    }));

    await expect(api.analyze('INC-TEST-001')).rejects.toMatchObject({
      name: 'ApiError',
      code: 'ai_unavailable',
      message: 'AI service unavailable',
      status: 502,
    });
    await expect(api.analyze('INC-TEST-002')).rejects.toBeInstanceOf(ApiError);
  });
});