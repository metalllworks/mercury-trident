import type { ReactNode } from 'react';

/** "Nothing's here. Lucky you!" / "PLEASE assign something." */
export function EmptyState({ children, className = '' }: { children: ReactNode; className?: string }) {
  return <div className={`flex min-h-32 items-center justify-center px-4 py-10 text-center text-lg text-muted ${className}`}>{children}</div>;
}

export function ErrorState({ error, onRetry }: { error: string; onRetry?: () => void }) {
  return (
    <div className="flex flex-col items-center justify-center gap-3 px-4 py-10 text-center">
      <p className="text-lg text-red-300">{error}</p>
      {onRetry && (
        <button className="btn-ghost btn-sm" onClick={onRetry}>
          Try again
        </button>
      )}
    </div>
  );
}
