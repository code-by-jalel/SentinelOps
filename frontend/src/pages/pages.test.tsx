// @vitest-environment jsdom
import { cleanup, fireEvent, render, screen } from '@testing-library/react';
import { afterEach, describe, expect, it, vi } from 'vitest';
import { MemoryRouter, Route, Routes } from 'react-router-dom';
import { Security } from './Security';
import { IncidentDetails } from './IncidentDetails';
import { Overview } from './Overview';
import App from '../App';
import { ErrorBoundary } from '../components/ErrorBoundary';
import { IncidentStatus } from '../components/Shared';
import { ApiError, api } from '../services/api';
import { mockApi } from '../mocks/data';
import noReportDetail from '../mocks/real/detail-no-report.json';
import withReportDetail from '../mocks/real/detail-with-report.json';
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
    mockApi.listIncidents(),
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

async function renderIncidentDetailWithFetch(detail: IncidentDetail) {
  vi.stubGlobal('fetch', vi.fn().mockResolvedValue({
    ok: true,
    status: 200,
    json: async () => detail,
  }));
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

describe('render error boundary', () => {
  it('shows the error text and a route back to incidents', () => {
    vi.spyOn(console, 'error').mockImplementation(() => undefined);
    function BrokenPage(): never {
      throw new Error('render failure details');
    }

    render(
      <MemoryRouter>
        <ErrorBoundary><BrokenPage /></ErrorBoundary>
      </MemoryRouter>,
    );

    expect(screen.getByText('Something went wrong on this page')).toBeTruthy();
    expect(screen.getByText('render failure details')).toBeTruthy();
    expect(screen.getByRole('link', { name: 'Back to incidents' }).getAttribute('href')).toBe('/incidents');
    expect(console.error).toHaveBeenCalled();
  });
});

describe('nullable incident status', () => {
  it('renders a placeholder for a null status', () => {
    render(<IncidentStatus status={null} />);
    expect(screen.getByText('—')).toBeTruthy();
  });
});

describe('incident details', () => {
  it.each([
    ['detail without a report', noReportDetail],
    ['detail with a report', withReportDetail],
  ])('renders the Created history entry for %s responses', async (_label, fixture) => {
    await renderIncidentDetailWithFetch(fixture as IncidentDetail);
    expect(await screen.findByText('Created')).toBeTruthy();
  });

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

  it('shows previous analysis reports and automatic reopen history', async () => {
    const detail = await mockApi.incident('INC-PAYMENT-001');
    await renderIncidentDetail(detail);
    fireEvent.click(await screen.findByText('Previous reports'));
    expect(screen.getByText(/Earlier analysis found elevated CPU/)).toBeTruthy();

    cleanup();
    const reopened = await mockApi.incident('INC-IDENTITY-001');
    await renderIncidentDetail(reopened);
    expect(await screen.findByText(/Automatic \(system · auto-reopened\)/)).toBeTruthy();
  });

  it.each([
    ['INC-PAYMENT-001', ['Acknowledge', 'Resolve'], ['Reopen']],
    ['INC-INVENTORY-ACTIVE-001', ['Resolve'], ['Acknowledge', 'Reopen']],
    ['INC-CHECKOUT-RESOLVED-001', ['Reopen'], ['Acknowledge', 'Resolve']],
    ['INC-IDENTITY-001', ['Acknowledge', 'Resolve'], ['Reopen']],
  ])('shows only valid lifecycle actions for %s', async (incidentId, allowed, disallowed) => {
    const detail = await mockApi.incident(incidentId);
    await renderIncidentDetail(detail);

    for (const action of allowed) expect(await screen.findByRole('button', { name: action })).toBeTruthy();
    for (const action of disallowed) expect(screen.queryByRole('button', { name: action })).toBeNull();
  });

  it('requires a non-whitespace reason before confirming a status change', async () => {
    const detail = await mockApi.incident('INC-PAYMENT-001');
    await renderIncidentDetail(detail);
    fireEvent.click(await screen.findByRole('button', { name: 'Resolve' }));

    const confirm = screen.getByRole('button', { name: 'Confirm' }) as HTMLButtonElement;
    expect(confirm.disabled).toBe(true);
    fireEvent.change(screen.getByLabelText('Reason (required)'), { target: { value: '   ' } });
    expect(confirm.disabled).toBe(true);
    fireEvent.change(screen.getByLabelText('Reason (required)'), { target: { value: 'Service recovered' } });
    expect(confirm.disabled).toBe(false);
  });

  it('shows a friendly 409 and refreshes the incident', async () => {
    const detail = await mockApi.incident('INC-PAYMENT-001');
    const incidentSpy = vi.spyOn(api, 'incident').mockResolvedValue(detail);
    vi.spyOn(api, 'resolveIncident').mockRejectedValue(
      new ApiError(409, 'invalid_status_transition', 'Transition is not allowed'),
    );
    await renderIncidentDetail(detail);

    fireEvent.click(await screen.findByRole('button', { name: 'Resolve' }));
    fireEvent.change(screen.getByLabelText('Reason (required)'), { target: { value: 'Service recovered' } });
    fireEvent.click(screen.getByRole('button', { name: 'Confirm' }));

    expect((await screen.findByRole('alert')).textContent).toContain('The incident changed in the meantime - refreshed');
    expect(incidentSpy).toHaveBeenCalledTimes(2);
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
      message: 'The AI engine is unavailable. Try again later.',
      status: 502,
    });
    await expect(api.analyze('INC-TEST-002')).rejects.toBeInstanceOf(ApiError);
  });

  it('parses FastAPI validation error lists', async () => {
    vi.stubGlobal('fetch', vi.fn().mockResolvedValue({
      ok: false,
      status: 422,
      json: async () => ({
        detail: [{ loc: ['body', 'reason'], msg: 'reason must contain non-whitespace characters', type: 'value_error' }],
      }),
    }));

    await expect(api.resolveIncident('INC-TEST-001', ' '))
      .rejects.toMatchObject({
        name: 'ApiError',
        code: 'validation_error',
        message: 'reason must contain non-whitespace characters',
        status: 422,
      });
  });
});