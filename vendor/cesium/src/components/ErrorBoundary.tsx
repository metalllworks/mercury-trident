import { Component, type ErrorInfo, type ReactNode } from 'react';
import { TriangleAlert } from 'lucide-react';

interface State { error: Error | null }

/** Catches render errors (and failed lazy chunk loads after a deploy) so one page can't blank the app. */
export class ErrorBoundary extends Component<{ children: ReactNode }, State> {
  state: State = { error: null };

  static getDerivedStateFromError(error: Error): State {
    return { error };
  }

  componentDidCatch(error: Error, info: ErrorInfo) {
    console.error('page error', error, info.componentStack);
  }

  render() {
    const { error } = this.state;
    if (!error) return this.props.children;
    const chunk = /Loading chunk|dynamically imported module|Failed to fetch/i.test(error.message);
    return (
      <div className="flex min-h-[calc(var(--app-h)*0.5)] flex-col items-center justify-center gap-4 p-6 text-center">
        <TriangleAlert size={48} aria-hidden className="mx-auto text-red-300" />
        <h1 className="text-2xl font-bold">{chunk ? 'Cinnabar was updated' : 'Something broke on this page'}</h1>
        <p className="max-w-md text-white/70">
          {chunk ? 'Reload to get the newest version.' : 'Try reloading. If it keeps happening, tell your teacher or the site admin.'}
        </p>
        <div className="flex gap-3">
          <button className="btn-primary" onClick={() => window.location.reload()}>Reload</button>
          <button className="btn-ghost" onClick={() => { this.setState({ error: null }); window.history.back(); }}>Go back</button>
        </div>
      </div>
    );
  }
}
