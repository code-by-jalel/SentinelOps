import { Component, type ErrorInfo, type ReactNode } from 'react';
import { Link } from 'react-router-dom';

interface ErrorBoundaryProps {
	children: ReactNode;
}

interface ErrorBoundaryState {
	error: Error | null;
}

export class ErrorBoundary extends Component<ErrorBoundaryProps, ErrorBoundaryState> {
	state: ErrorBoundaryState = { error: null };

	static getDerivedStateFromError(error: Error): ErrorBoundaryState {
		return { error };
	}

	componentDidCatch(error: Error, errorInfo: ErrorInfo) {
		console.error('Page render failed', error, errorInfo);
	}

	render() {
		if (this.state.error) {
			return (
				<section className="content page-content error-boundary" role="alert">
					<h2>Something went wrong on this page</h2>
					<pre>{this.state.error.message}</pre>
					<Link className="back-link" to="/incidents">Back to incidents</Link>
				</section>
			);
		}
		return this.props.children;
	}
}
