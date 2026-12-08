import { useId } from 'react';
import clsx from 'clsx';
import type { AvatarLook } from '@/lib/types';
import { shade } from '@/lib/colors';
import { BACKGROUNDS, DEFAULT_BACKGROUND, HEAD, MedalArt } from './art';

export const AVATAR_COLORS = [
  '#e2361f', '#e0457b', '#22c55e', '#f59e0b', '#3b7dd8', '#ef4444',
  '#14b8a6', '#f0502f', '#f97316', '#64748b', '#eab308', '#ec4899',
];

/** The person's own picture in a circle, or a plain coloured circle until they add one. */
function Face({ color, photo, p }: { color: string; photo?: string | null; p: string }) {
  return (
    <g>
      <defs>
        <clipPath id={`${p}face`}><circle cx="50" cy="60" r="31" /></clipPath>
        <radialGradient id={`${p}fg`} cx="0.35" cy="0.3" r="0.8">
          <stop offset="0" stopColor={shade(color, 22)} />
          <stop offset="1" stopColor={shade(color, -22)} />
        </radialGradient>
      </defs>
      <ellipse cx="50" cy="95" rx="26" ry="2.4" fill="#000" opacity="0.22" />
      {photo
        ? <image href={photo} x="19" y="29" width="62" height="62" preserveAspectRatio="xMidYMid slice" clipPath={`url(#${p}face)`} />
        : <circle cx="50" cy="60" r="31" fill={`url(#${p}fg)`} />}
      <circle cx="50" cy="60" r="31" fill="none" stroke="#fff" strokeOpacity="0.85" strokeWidth="1.6" />
    </g>
  );
}

/** Hats are drawn for a head top at y≈32 between x 34..66; this fits them onto the picture's circle. */
const HAT_FIT = 'translate(50 37) scale(1.55) translate(-50 -32)';

interface AvatarProps {
  look: AvatarLook;
  size?: number;
  className?: string;
  ring?: boolean;
  showMedal?: boolean;
  title?: string;
}

/** Circular profile picture (the "PFP" circle in the mockups). */
export function Avatar({ look, size = 48, className, ring = false, showMedal = false, title }: AvatarProps) {
  const p = useId().replace(/[:«»]/g, '');
  const bg = look.background ? BACKGROUNDS[look.background] : undefined;
  return (
    <span
      className={clsx('relative inline-block shrink-0 rounded-full', ring && 'border-2 border-white', className)}
      style={{ width: size, height: size }}
      title={title}
    >
      <svg viewBox="0 0 100 100" className="block h-full w-full overflow-hidden rounded-full" role="img" aria-label={title ?? 'avatar'}>
        <defs>
          <clipPath id={`${p}clip`}>
            <circle cx="50" cy="50" r="50" />
          </clipPath>
        </defs>
        <g clipPath={`url(#${p}clip)`}>
          {(bg ?? DEFAULT_BACKGROUND)(`${p}bg`)}
          <AvatarFigure look={look} p={p} />
        </g>
      </svg>
      {showMedal && look.medal && (
        <span className="absolute -right-1 -bottom-1 drop-shadow" style={{ width: size * 0.42, height: size * 0.42 }}>
          <MedalArt id={look.medal} size={size * 0.42} />
        </span>
      )}
    </span>
  );
}

/** The picture + hat (no background). */
export function AvatarFigure({ look, p }: { look: AvatarLook; p: string }) {
  const head = look.head ? HEAD[look.head] : undefined;
  return (
    <g>
      <Face color={look.color} photo={look.photo} p={p} />
      {head && <g transform={HAT_FIT}>{head(`${p}hd`)}</g>}
    </g>
  );
}

/** Previews zoom in on the part of the body each kind of item covers. */
const PREVIEW_VIEW: Record<string, string> = {
  head: '0 -6 100 100',
};

/** Square preview used in the shop / My Stuff. */
export function ItemPreview({ itemId, slot, size = 96, baseColor = '#e2361f', photo = null }: { itemId: string; slot: string; size?: number; baseColor?: string; photo?: string | null }) {
  const p = useId().replace(/[:«»]/g, '');
  if (slot === 'medal') return <MedalArt id={itemId} size={size} />;
  if (slot === 'background') {
    const bg = BACKGROUNDS[itemId] ?? DEFAULT_BACKGROUND;
    return (
      <svg viewBox="0 0 100 100" width={size} height={size} className="rounded-xl" aria-hidden>
        {bg(`${p}bg`)}
      </svg>
    );
  }
  const look: AvatarLook = {
    color: baseColor,
    head: slot === 'head' ? itemId : null,
    face: slot === 'face' ? itemId : null,
    body: slot === 'body' ? itemId : null,
    background: null,
    photo,
  };
  return (
    <svg viewBox={PREVIEW_VIEW[slot] ?? '0 0 100 100'} width={size} height={size} aria-hidden>
      <AvatarFigure look={look} p={p} />
    </svg>
  );
}

export const RARITY_COLOR: Record<string, string> = {
  common: '#9ca3af',
  uncommon: '#22c55e',
  rare: '#3b82f6',
  epic: '#f0502f',
  legendary: '#f59e0b',
  mythic: '#ff3d9a',
};
