interface StatusProps {
	online: boolean | null;
}

export function Status({ online }: StatusProps) {
	const stateClass = online ? 'up' : online === false ? 'down' : '';
	const label = online
		? 'Backend connected'
		: online === false
			? 'Backend unavailable'
			: 'Checking backend…';

	return (
		<span className={`status ${stateClass}`}>
			<i aria-hidden="true" />
			{label}
		</span>
	);
}
