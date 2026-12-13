import { useEffect, useState } from 'react';
import { BrowserRouter, Navigate, NavLink, Route, Routes, useLocation } from 'react-router-dom';
import { Status, type BackendHealth } from './components/Status';
import { ErrorBoundary } from './components/ErrorBoundary';
import { Incidents } from './pages/Incidents';
import { IncidentDetails } from './pages/IncidentDetails';
import { Overview } from './pages/Overview';
import { Recommendations } from './pages/Recommendations';
import { Security } from './pages/Security';
import { Services } from './pages/Services';
import { ApiError, api, areMocksEnabled } from './services/api';
import type { EventItem, Incident } from './types';
import './style.css';
import './navigation.css';
import './pages.css';

const navigation = [
	{ to: '/', label: 'Overview', end: true },
	{ to: '/incidents', label: 'Incidents' },
	{ to: '/security', label: 'Security' },
	{ to: '/services', label: 'Services' },
	{ to: '/recommendations', label: 'Recommendations' },
];

export default function App() {
	return (
		<BrowserRouter>
			<AppShell />
		</BrowserRouter>
	);
}

function AppShell() {
	const { search, pathname } = useLocation();
	const [health, setHealth] = useState<BackendHealth>(null);
	const [events, setEvents] = useState<EventItem[]>([]);
	const [incidents, setIncidents] = useState<Incident[]>([]);
	const [loading, setLoading] = useState(true);
	const [loadError, setLoadError] = useState<string | null>(null);
	const [analysisRunning, setAnalysisRunning] = useState(false);
	const [refreshVersion, setRefreshVersion] = useState(0);

	useEffect(() => {
		if (analysisRunning) return;

		let active = true;
		const refreshHealth = async () => {
			try {
				await api.health();
				if (active) setHealth('connected');
			} catch (error: unknown) {
				if (!active) return;
				setHealth(error instanceof ApiError && error.status === 503 && error.code === 'database_unavailable'
					? 'database-unavailable'
					: 'offline');
			}
		};

		const refreshData = async () => {
			try {
				const [eventResponse, incidentResponse] = await Promise.all([
					api.events(),
					api.listIncidents(),
				]);
				if (active) {
					setEvents(eventResponse.items);
					setIncidents(incidentResponse.items);
					setLoadError(null);
				}
			} catch (error: unknown) {
				if (active) setLoadError(error instanceof Error ? error.message : 'The backend could not be reached.');
			} finally {
				if (active) setLoading(false);
			}
		};

		const refresh = () => { void refreshHealth(); void refreshData(); };
		refresh();
		const timer = window.setInterval(refresh, 10_000);

		return () => {
			active = false;
			window.clearInterval(timer);
		};
	}, [analysisRunning, refreshVersion]);

	const pageProps = {
		events,
		incidents,
		loading,
		error: loadError,
		onRetry: () => {
			setLoading(true);
			setRefreshVersion((version) => version + 1);
		},
		onRefresh: () => setRefreshVersion((version) => version + 1),
	};

	return (
		<main>
			{areMocksEnabled() && <div className="mock-data-badge">MOCK DATA</div>}
			<header>
				<div className="brand">
					<div className="mark">S</div>
					<div><h1>SentinelOps</h1><p>AI Site Reliability Operations</p></div>
				</div>
				<Status health={health} />
			</header>

			<nav aria-label="Main navigation" className="navigation">
				{navigation.map(({ to, label, end }) => (
					<NavLink
						className={({ isActive }) => `nav-link${isActive ? ' active' : ''}`}
						end={end}
						key={to}
						to={`${to}${search}`}
					>
						{label}
					</NavLink>
				))}
			</nav>

			<ErrorBoundary key={pathname}>
				<Routes>
					<Route path="/" element={<Overview {...pageProps} />} />
					<Route path="/incidents" element={<Incidents {...pageProps} />} />
					<Route
						path="/incidents/:id"
						element={(
							<IncidentDetails
								onAnalysisChange={setAnalysisRunning}
								onRefresh={pageProps.onRefresh}
							/>
						)}
					/>
					<Route path="/security" element={<Security {...pageProps} />} />
					<Route path="/services" element={<Services {...pageProps} />} />
					<Route path="/recommendations" element={<Recommendations {...pageProps} />} />
					<Route path="*" element={<Navigate replace to="/" />} />
				</Routes>
			</ErrorBoundary>
		</main>
	);
}
