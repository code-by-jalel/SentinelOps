export type BackendHealth = 'connected' | 'database-unavailable' | 'offline' | null;

export function Status({ health }: { health: BackendHealth }) {
	const stateClass = health === 'connected'
		? 'up'
		: health === 'database-unavailable'
			? 'warning'
			: health === 'offline' ? 'down' : '';
	const label = health === 'connected'
		? 'Backend connected'
		: health === 'database-unavailable'
			? 'Database unavailable'
			: health === 'offline'
				? 'Backend offline'
			: 'Checking backend…';

	return (
		<span className={`status ${stateClass}`}>
			<i aria-hidden="true" />
			{label}
		</span>
	);
}
