import clsx from 'clsx';

export function Spinner({ size = 28, className }: { size?: number; className?: string }) {
  return (
    <span role="status" aria-label="Loading" className={clsx('inline-block', className)} style={{ width: size, height: size }}>
      <svg viewBox="0 0 50 50" className="h-full w-full animate-spin">
        <circle cx="25" cy="25" r="20" fill="none" stroke="rgba(255,255,255,0.15)" strokeWidth="6" />
        <path d="M25 5 A20 20 0 0 1 45 25" fill="none" stroke="#ff9b7e" strokeWidth="6" strokeLinecap="round" />
      </svg>
    </span>
  );
}

export function PageLoader({ label = 'Loading…' }: { label?: string }) {
  return (
    <div className="flex min-h-[calc(var(--app-h)*0.4)] flex-col items-center justify-center gap-3 text-muted">
      <Spinner size={40} />
      <span>{label}</span>
    </div>
  );
}
