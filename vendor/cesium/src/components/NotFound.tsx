import { Link } from 'react-router';

export function NotFound() {
  return (
    <div className="flex min-h-[calc(var(--app-h)*0.6)] flex-col items-center justify-center gap-4 text-center">
      <p className="text-7xl font-bold text-cs-soft">404</p>
      <h1 className="text-2xl font-bold">That page doesn&apos;t exist.</h1>
      <Link to="/" className="btn-primary">Go home</Link>
    </div>
  );
}
