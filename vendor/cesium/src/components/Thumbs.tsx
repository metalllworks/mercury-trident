import type { ReactElement } from 'react';
import clsx from 'clsx';
import { modeInfo } from '@/games/catalog';
import { shade } from '@/lib/colors';
import { ModeIcon } from '@/components/icons';

const ICONS: Record<string, ReactElement> = {
  atom: (
    <g fill="none" strokeWidth="5">
      <ellipse cx="50" cy="50" rx="38" ry="14" />
      <ellipse cx="50" cy="50" rx="38" ry="14" transform="rotate(60 50 50)" />
      <ellipse cx="50" cy="50" rx="38" ry="14" transform="rotate(120 50 50)" />
      <circle cx="50" cy="50" r="6" fill="currentColor" />
    </g>
  ),
  flask: (
    <g fill="none" strokeWidth="5" strokeLinejoin="round">
      <path d="M38 14h24M42 14v26L20 82a6 6 0 0 0 5 8h50a6 6 0 0 0 5-8L58 40V14" />
      <path d="M30 66h40" />
    </g>
  ),
  book: (
    <g fill="none" strokeWidth="5" strokeLinejoin="round">
      <path d="M50 26C40 18 24 18 14 22v56c10-4 26-4 36 4 10-8 26-8 36-4V22c-10-4-26-4-36 4z" />
      <path d="M50 26v56" />
    </g>
  ),
  globe: (
    <g fill="none" strokeWidth="5">
      <circle cx="50" cy="50" r="36" />
      <ellipse cx="50" cy="50" rx="16" ry="36" />
      <path d="M14 50h72M20 32h60M20 68h60" />
    </g>
  ),
  calc: (
    <g fill="none" strokeWidth="5" strokeLinecap="round">
      <path d="M30 30h20M40 20v20M60 30h16M28 64l14 14M42 64L28 78M60 66h16M60 76h16" />
    </g>
  ),
  palette: (
    <g fill="none" strokeWidth="5">
      <path d="M50 14C28 14 12 30 12 50s16 36 34 36c6 0 8-4 6-8s0-8 6-8h10c10 0 20-8 20-22 0-20-18-34-38-34z" />
      <circle cx="32" cy="44" r="4" fill="currentColor" />
      <circle cx="44" cy="30" r="4" fill="currentColor" />
      <circle cx="62" cy="30" r="4" fill="currentColor" />
    </g>
  ),
  music: (
    <g fill="none" strokeWidth="5">
      <path d="M38 72V24l40-8v48" />
      <circle cx="30" cy="72" r="9" fill="currentColor" />
      <circle cx="70" cy="64" r="9" fill="currentColor" />
    </g>
  ),
  dna: (
    <g fill="none" strokeWidth="5">
      <path d="M32 10c0 26 36 26 36 52s-36 26-36 28M68 10c0 26-36 26-36 52s36 26 36 28" />
      <path d="M38 24h24M38 48h24M38 76h24" />
    </g>
  ),
  rocket: (
    <g fill="none" strokeWidth="5" strokeLinejoin="round">
      <path d="M50 10c16 12 20 32 14 52H36c-6-20-2-40 14-52z" />
      <circle cx="50" cy="36" r="7" />
      <path d="M36 62l-12 14h16M64 62l12 14H60M44 72l6 16 6-16" />
    </g>
  ),
  code: (
    <g fill="none" strokeWidth="6" strokeLinecap="round" strokeLinejoin="round">
      <path d="M34 28L14 50l20 22M66 28l20 22-20 22M56 20L44 80" />
    </g>
  ),
};

export const CLASS_THEMES = Object.keys(ICONS);

/** Class thumbnail: a flat block of the class colour, one subject mark, and the class name. */
export function ClassThumb({
  color, theme, name, bannerUrl, className, showName = true, big = false,
}: {
  color: string; theme: string; name: string; bannerUrl?: string | null; className?: string; showName?: boolean; big?: boolean;
}) {
  return (
    <div className={clsx('relative flex items-end overflow-hidden', className)} style={{ background: color }}>
      {bannerUrl ? (
        <>
          <img src={bannerUrl} alt="" className="absolute inset-0 h-full w-full object-cover" loading="lazy" />
          <div className="absolute inset-x-0 bottom-0 h-1/2 bg-gradient-to-t from-black/60 to-transparent" aria-hidden />
        </>
      ) : (
        <svg viewBox="0 0 100 100" className="absolute -right-[4%] -top-[10%] h-[85%] opacity-20" stroke="#fff" color="#fff" aria-hidden>
          {ICONS[theme] ?? ICONS.atom}
        </svg>
      )}
      {showName && (
        <span className={clsx('relative z-10 font-semibold leading-tight text-white', big ? 'p-6 text-4xl sm:text-6xl' : 'p-4 text-lg sm:text-xl')}>
          {name}
        </span>
      )}
    </div>
  );
}

/** Activity thumbnail for the Scheduled row: mode colour, its icon, its name. */
export function ActivityThumb({ mode, className, label }: { mode: string; className?: string; label?: string }) {
  const m = modeInfo(mode);
  return (
    <div className={clsx('relative flex flex-col justify-between overflow-hidden p-4 text-white', className)} style={{ background: shade(m.color, -10) }}>
      <ModeIcon mode={mode} className="h-8 w-8" />
      <span className="text-base font-semibold leading-tight">{label ?? m.name}</span>
    </div>
  );
}
