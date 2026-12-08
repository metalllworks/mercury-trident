/* eslint-disable react-refresh/only-export-components */
import type { ReactElement } from 'react';
import { Award, BookOpen, Brain, Coins, Crown, Flame, Gamepad2, Gift, GraduationCap, Hand, Target, Trophy, type LucideIcon } from 'lucide-react';

/**
 * Original SVG art for Cesium's avatar ("Prism") and every shop item.
 * All art is drawn in a 100x100 viewBox. `p` is a unique id prefix for gradients.
 */

type Art = (p: string) => ReactElement;

// ---------------------------------------------------------------------------
// Backgrounds
// ---------------------------------------------------------------------------
const stars = (n: number, seed: number, color = '#fff') => {
  const out: ReactElement[] = [];
  let s = seed;
  const r = () => ((s = (s * 9301 + 49297) % 233280) / 233280);
  for (let i = 0; i < n; i++) {
    out.push(<circle key={i} cx={r() * 100} cy={r() * 100} r={0.4 + r() * 1.1} fill={color} opacity={0.4 + r() * 0.6} />);
  }
  return out;
};

export const BACKGROUNDS: Record<string, Art> = {
  bg_lab: (p) => (
    <g>
      <defs>
        <linearGradient id={`${p}g`} x1="0" y1="0" x2="0" y2="1">
          <stop offset="0" stopColor="#5a1a10" />
          <stop offset="1" stopColor="#1a0806" />
        </linearGradient>
      </defs>
      <rect width="100" height="100" fill={`url(#${p}g)`} />
      <rect y="78" width="100" height="22" fill="#2a0d09" />
      <path d="M12 60h8v-12h-2v-6h-4v6h-2z M14 66 l-6 12h20l-6-12z" fill="#e2361f" opacity="0.5" />
      <path d="M78 52h6v10l7 16h-20l7-16z" fill="#21c7a8" opacity="0.45" />
      {[[20, 30, 2], [84, 40, 1.5], [70, 20, 2.5], [30, 14, 1.2]].map(([x, y, r], i) => (
        <circle key={i} cx={x} cy={y} r={r} fill="#ff9b7e" opacity="0.5" />
      ))}
    </g>
  ),
  bg_sunset: (p) => (
    <g>
      <defs>
        <linearGradient id={`${p}g`} x1="0" y1="0" x2="0" y2="1">
          <stop offset="0" stopColor="#ff7eb3" />
          <stop offset="0.6" stopColor="#ff9a44" />
          <stop offset="1" stopColor="#ffd36e" />
        </linearGradient>
      </defs>
      <rect width="100" height="100" fill={`url(#${p}g)`} />
      <circle cx="50" cy="72" r="22" fill="#fff3b0" opacity="0.85" />
      <path d="M0 82 Q25 74 50 82 T100 82 V100 H0z" fill="#b3416b" opacity="0.6" />
    </g>
  ),
  bg_ocean: (p) => (
    <g>
      <defs>
        <linearGradient id={`${p}g`} x1="0" y1="0" x2="0" y2="1">
          <stop offset="0" stopColor="#5ad1ff" />
          <stop offset="1" stopColor="#0b4f9c" />
        </linearGradient>
      </defs>
      <rect width="100" height="100" fill={`url(#${p}g)`} />
      {[30, 50, 70, 88].map((y, i) => (
        <path key={y} d={`M0 ${y} Q12.5 ${y - 5} 25 ${y} T50 ${y} T75 ${y} T100 ${y}`} fill="none" stroke="#fff" strokeWidth="2" opacity={0.15 + i * 0.08} />
      ))}
    </g>
  ),
  bg_forest: (p) => (
    <g>
      <defs>
        <linearGradient id={`${p}g`} x1="0" y1="0" x2="0" y2="1">
          <stop offset="0" stopColor="#a8e6a3" />
          <stop offset="1" stopColor="#2f7a3b" />
        </linearGradient>
      </defs>
      <rect width="100" height="100" fill={`url(#${p}g)`} />
      {[[10, 70], [26, 62], [74, 64], [90, 72], [50, 80]].map(([x, y], i) => (
        <path key={i} d={`M${x} ${y! - 30} L${x! - 12} ${y} H${x! + 12} Z`} fill="#1e5a2a" opacity="0.75" />
      ))}
      <rect y="88" width="100" height="12" fill="#2a5e2f" />
    </g>
  ),
  bg_snow: (p) => (
    <g>
      <defs>
        <linearGradient id={`${p}g`} x1="0" y1="0" x2="0" y2="1">
          <stop offset="0" stopColor="#bfe3ff" />
          <stop offset="1" stopColor="#eaf6ff" />
        </linearGradient>
      </defs>
      <rect width="100" height="100" fill={`url(#${p}g)`} />
      {stars(40, 7, '#ffffff')}
      <path d="M0 86 Q30 78 60 86 T100 84 V100 H0z" fill="#fff" />
    </g>
  ),
  bg_space: (p) => (
    <g>
      <defs>
        <radialGradient id={`${p}g`} cx="0.3" cy="0.3" r="1">
          <stop offset="0" stopColor="#1d2a6b" />
          <stop offset="1" stopColor="#05060f" />
        </radialGradient>
      </defs>
      <rect width="100" height="100" fill={`url(#${p}g)`} />
      {stars(55, 3)}
      <circle cx="82" cy="20" r="9" fill="#e07a2e" />
      <ellipse cx="82" cy="20" rx="15" ry="3.5" fill="none" stroke="#f5c78a" strokeWidth="1.5" />
    </g>
  ),
  bg_city: (p) => (
    <g>
      <defs>
        <linearGradient id={`${p}g`} x1="0" y1="0" x2="0" y2="1">
          <stop offset="0" stopColor="#0d0b2b" />
          <stop offset="1" stopColor="#3a1f6b" />
        </linearGradient>
      </defs>
      <rect width="100" height="100" fill={`url(#${p}g)`} />
      {stars(18, 11)}
      {[[0, 60, 16], [16, 48, 14], [30, 66, 12], [42, 40, 16], [58, 58, 14], [72, 46, 12], [84, 62, 16]].map(([x, y, w], i) => (
        <g key={i}>
          <rect x={x} y={y} width={w} height={100 - y!} fill="#160f33" />
          {Array.from({ length: Math.floor((100 - y!) / 8) }).map((_, j) => (
            <rect key={j} x={x! + 3} y={y! + 4 + j * 8} width="3" height="3" fill="#ffd36e" opacity={(i + j) % 3 === 0 ? 0.9 : 0.25} />
          ))}
        </g>
      ))}
    </g>
  ),
  bg_candy: (p) => (
    <g>
      <defs>
        <pattern id={`${p}s`} width="14" height="14" patternUnits="userSpaceOnUse" patternTransform="rotate(45)">
          <rect width="14" height="14" fill="#ffc4e1" />
          <rect width="7" height="14" fill="#ff8fc7" />
        </pattern>
      </defs>
      <rect width="100" height="100" fill={`url(#${p}s)`} />
      <circle cx="18" cy="20" r="7" fill="#fff" opacity="0.6" />
      <circle cx="84" cy="80" r="9" fill="#fff" opacity="0.5" />
    </g>
  ),
  bg_grid: (p) => (
    <g>
      <defs>
        <linearGradient id={`${p}g`} x1="0" y1="0" x2="0" y2="1">
          <stop offset="0" stopColor="#1a0536" />
          <stop offset="0.55" stopColor="#5b1677" />
          <stop offset="0.56" stopColor="#14002a" />
          <stop offset="1" stopColor="#14002a" />
        </linearGradient>
        <linearGradient id={`${p}sun`} x1="0" y1="0" x2="0" y2="1">
          <stop offset="0" stopColor="#ffd36e" />
          <stop offset="1" stopColor="#ff3d9a" />
        </linearGradient>
      </defs>
      <rect width="100" height="100" fill={`url(#${p}g)`} />
      <circle cx="50" cy="46" r="18" fill={`url(#${p}sun)`} />
      {[60, 66, 74, 84, 96].map((y) => (
        <line key={y} x1="0" y1={y} x2="100" y2={y} stroke="#ff3d9a" strokeWidth="0.8" opacity="0.8" />
      ))}
      {[-60, -30, 0, 30, 60, 90, 120, 150].map((x) => (
        <line key={x} x1="50" y1="56" x2={x} y2="100" stroke="#ff3d9a" strokeWidth="0.8" opacity="0.8" />
      ))}
    </g>
  ),
  bg_matrix: () => (
    <g>
      <rect width="100" height="100" fill="#020a04" />
      {Array.from({ length: 12 }).map((_, i) => (
        <g key={i}>
          {Array.from({ length: 10 }).map((__, j) => (
            <rect key={j} x={i * 8.5 + 2} y={((j * 11 + i * 17) % 100)} width="3" height="5" fill="#22c55e" opacity={((i * 7 + j * 3) % 10) / 12 + 0.1} />
          ))}
        </g>
      ))}
    </g>
  ),
  bg_aurora: (p) => (
    <g>
      <defs>
        <linearGradient id={`${p}a`} x1="0" y1="0" x2="1" y2="1">
          <stop offset="0" stopColor="#21e6a1" stopOpacity="0.8" />
          <stop offset="1" stopColor="#e2361f" stopOpacity="0.2" />
        </linearGradient>
      </defs>
      <rect width="100" height="100" fill="#06122b" />
      {stars(25, 5)}
      <path d="M-10 40 Q20 10 50 35 T110 25 L110 55 Q80 45 50 60 T-10 60z" fill={`url(#${p}a)`} />
      <path d="M-10 60 Q30 40 60 58 T110 50 L110 66 Q70 60 40 72 T-10 74z" fill="#d65db1" opacity="0.35" />
    </g>
  ),
  bg_rainbow: () => (
    <g>
      <rect width="100" height="100" fill="#bfe9ff" />
      {['#ff4d4d', '#ff9f43', '#ffd93d', '#6bd66b', '#4dabff', '#ff7a5c'].map((c, i) => (
        <path key={c} d={`M${4 + i * 5} 100 A${46 - i * 5} ${46 - i * 5} 0 0 1 ${96 - i * 5} 100`} fill="none" stroke={c} strokeWidth="5" />
      ))}
      <circle cx="16" cy="94" r="10" fill="#fff" />
      <circle cx="86" cy="94" r="10" fill="#fff" />
    </g>
  ),
  bg_volcano: (p) => (
    <g>
      <defs>
        <linearGradient id={`${p}g`} x1="0" y1="0" x2="0" y2="1">
          <stop offset="0" stopColor="#2b0505" />
          <stop offset="1" stopColor="#7a1a0a" />
        </linearGradient>
      </defs>
      <rect width="100" height="100" fill={`url(#${p}g)`} />
      <path d="M10 100 L42 46 H58 L90 100z" fill="#2a1410" />
      <path d="M44 46 Q50 38 56 46 L60 60 Q50 54 40 62z" fill="#ff5a1f" />
      <path d="M48 46 L44 80 M52 46 L58 74" stroke="#ff9a3c" strokeWidth="2.5" />
      {[[30, 20], [64, 14], [74, 30], [40, 28]].map(([x, y], i) => (
        <circle key={i} cx={x} cy={y} r="2" fill="#ff9a3c" opacity="0.8" />
      ))}
    </g>
  ),
  bg_gold: (p) => (
    <g>
      <defs>
        <radialGradient id={`${p}g`} cx="0.5" cy="0.4" r="0.8">
          <stop offset="0" stopColor="#fff1a8" />
          <stop offset="1" stopColor="#b8860b" />
        </radialGradient>
      </defs>
      <rect width="100" height="100" fill={`url(#${p}g)`} />
      {[[14, 80], [26, 88], [80, 84], [90, 74], [70, 92], [8, 66]].map(([x, y], i) => (
        <g key={i}>
          <ellipse cx={x} cy={y} rx="8" ry="4" fill="#d4a017" stroke="#8a6508" strokeWidth="1" />
        </g>
      ))}
    </g>
  ),
  bg_galaxy: (p) => (
    <g>
      <defs>
        <radialGradient id={`${p}g`} cx="0.5" cy="0.5" r="0.7">
          <stop offset="0" stopColor="#ff9bf5" />
          <stop offset="0.25" stopColor="#e2361f" />
          <stop offset="0.6" stopColor="#1b1a5e" />
          <stop offset="1" stopColor="#03030c" />
        </radialGradient>
      </defs>
      <rect width="100" height="100" fill={`url(#${p}g)`} />
      <path d="M50 50 m-30 0 a30 12 -20 1 0 60 0 a30 12 -20 1 0 -60 0" fill="none" stroke="#fff" strokeOpacity="0.25" strokeWidth="3" />
      {stars(60, 13)}
    </g>
  ),
  bg_cesium: (p) => (
    <g>
      <defs>
        <radialGradient id={`${p}g`} cx="0.5" cy="0.5" r="0.7">
          <stop offset="0" stopColor="#7ee8ff" />
          <stop offset="0.35" stopColor="#1e7bff" />
          <stop offset="1" stopColor="#050a2a" />
        </radialGradient>
      </defs>
      <rect width="100" height="100" fill={`url(#${p}g)`} />
      {[0, 60, 120].map((r) => (
        <ellipse key={r} cx="50" cy="50" rx="44" ry="14" fill="none" stroke="#bff4ff" strokeOpacity="0.45" strokeWidth="1.5" transform={`rotate(${r} 50 50)`} />
      ))}
      <text x="8" y="16" fontSize="10" fontWeight="800" fill="#e6fbff" opacity="0.8" fontFamily="'Mercury Sans', Figtree, sans-serif">Cs</text>
      <text x="8" y="25" fontSize="5" fill="#e6fbff" opacity="0.7" fontFamily="'Mercury Sans', Figtree, sans-serif">55</text>
    </g>
  ),
};

export const DEFAULT_BACKGROUND: Art = () => <rect width="100" height="100" fill="#3a1712" />;

// ---------------------------------------------------------------------------
// The body ("Prism"): a soft triangle with gently bowed sides and round corners.
// Every item below is drawn for this exact shape (apex ~y16, eyes y60, base ~y91).
// ---------------------------------------------------------------------------
export const BODY_PATH =
  'M44.6 22.4 Q50 11.5 55.4 22.4 Q75.5 46 84.2 78.6 Q88.6 89.2 77.4 89.6 Q50 93.4 22.6 89.6 Q11.4 89.2 15.8 78.6 Q24.5 46 44.6 22.4 Z';

/** Clips clothing to the body so it always follows the outline. */
const OnBody = ({ p, children }: { p: string; children: ReactElement | ReactElement[] }) => (
  <g>
    <defs>
      <clipPath id={`${p}clip`}>
        <path d={BODY_PATH} />
      </clipPath>
    </defs>
    <g clipPath={`url(#${p}clip)`}>{children}</g>
  </g>
);

const INK = '#1b1826';

// ---------------------------------------------------------------------------
// Body items: drawn in two layers (behind the character, and in front)
// ---------------------------------------------------------------------------
export const BODY_BACK: Record<string, Art> = {
  body_cape: () => <path d="M33 40 Q14 80 16 97 H84 Q86 80 67 40 Z" fill="#9f2232" stroke="#6e1420" strokeWidth="1.2" strokeLinejoin="round" />,
  body_wings: () => (
    <g fill="#f3f5fb" stroke="#c3cbe0" strokeWidth="1" strokeLinejoin="round">
      <path d="M26 56 Q10 40 3 44 Q6 52 4 58 Q11 58 10 65 Q17 63 18 70 Q23 64 27 64 Z" />
      <path d="M74 56 Q90 40 97 44 Q94 52 96 58 Q89 58 90 65 Q83 63 82 70 Q77 64 73 64 Z" />
      <path d="M8 50 Q16 52 22 58 M9 61 Q16 61 21 64" fill="none" />
      <path d="M92 50 Q84 52 78 58 M91 61 Q84 61 79 64" fill="none" />
    </g>
  ),
  body_jetpack: () => (
    <g>
      <rect x="14" y="48" width="11" height="28" rx="5" fill="#a5adbd" stroke="#646c7c" strokeWidth="1.2" />
      <rect x="75" y="48" width="11" height="28" rx="5" fill="#a5adbd" stroke="#646c7c" strokeWidth="1.2" />
      <path d="M15.5 76 L19.5 92 L23.5 76 Z M76.5 76 L80.5 92 L84.5 76 Z" fill="#f08a3c" />
      <path d="M17.5 76 L19.5 85 L21.5 76 Z M78.5 76 L80.5 85 L82.5 76 Z" fill="#ffd27a" />
    </g>
  ),
  body_backpack: () => <rect x="18" y="46" width="64" height="40" rx="9" fill="#c46b2c" stroke="#8a4517" strokeWidth="1.2" />,
  body_flames: (p) => (
    <g>
      <defs>
        <radialGradient id={`${p}aura`} cx="0.5" cy="0.62" r="0.55">
          <stop offset="0.6" stopColor="#7ee8ff" stopOpacity="0.85" />
          <stop offset="1" stopColor="#d1311c" stopOpacity="0" />
        </radialGradient>
      </defs>
      <path d="M50 2 Q58 14 63 10 Q66 22 74 22 Q74 36 84 42 Q78 52 90 60 Q82 66 92 78 Q80 80 84 96 H16 Q20 80 8 78 Q18 66 10 60 Q22 52 16 42 Q26 36 26 22 Q34 22 37 10 Q42 14 50 2 Z" fill={`url(#${p}aura)`} />
    </g>
  ),
};

export const BODY_FRONT: Record<string, Art> = {
  body_bowtie: () => (
    <g stroke="#7d1e3e" strokeWidth="1" strokeLinejoin="round">
      <path d="M50 74 L40 68.5 Q38.5 74 40 79.5 Z M50 74 L60 68.5 Q61.5 74 60 79.5 Z" fill="#c2416b" />
      <rect x="47.5" y="71.5" width="5" height="5" rx="1.5" fill="#e0698f" />
    </g>
  ),
  body_scarf: (p) => (
    <g>
      <OnBody p={p}>
        <path d="M0 66 Q50 78 100 66 V76 Q50 88 0 76 Z" fill="#3b6fc7" />
        <path d="M0 69.5 Q50 81.5 100 69.5" fill="none" stroke="#ffffff" strokeWidth="0.8" strokeDasharray="2.4 2.4" opacity="0.6" />
      </OnBody>
      <path d="M58 79 L61 94 L67.5 93 L64.5 78 Z" fill="#2f5aa6" />
    </g>
  ),
  body_tie: () => (
    <g stroke="#7a1c28" strokeWidth="0.9" strokeLinejoin="round">
      <path d="M47 68 H53 L52 72 H48 Z" fill="#b5303b" />
      <path d="M48 72 H52 L54.5 85 L50 90 L45.5 85 Z" fill="#b5303b" />
    </g>
  ),
  body_hoodie: (p) => (
    <OnBody p={p}>
      <path d="M0 70 Q50 80 100 70 V100 H0 Z" fill="#474b5e" />
      <path d="M0 70 Q50 80 100 70" fill="none" stroke="#5c6176" strokeWidth="2" />
      <path d="M45 76 V84 M55 76 V84" stroke="#d9dbe6" strokeWidth="1.2" strokeLinecap="round" />
      <rect x="38" y="84" width="24" height="8" rx="2" fill="#3a3d4d" />
    </OnBody>
  ),
  body_backpack: () => (
    <g stroke="#8a4517" strokeWidth="2.6" fill="none" strokeLinecap="round">
      <path d="M36 50 Q34 68 31 86" />
      <path d="M64 50 Q66 68 69 86" />
    </g>
  ),
  body_lei: () => (
    <g>
      {Array.from({ length: 9 }).map((_, i) => {
        const t = i / 8;
        const x = 24 + t * 52;
        const y = 70 + Math.sin(t * Math.PI) * 7;
        return (
          <g key={i}>
            {[0, 72, 144, 216, 288].map((a) => (
              <circle key={a} cx={x + Math.cos((a * Math.PI) / 180) * 2.1} cy={y + Math.sin((a * Math.PI) / 180) * 2.1} r="1.9" fill={['#ff6b98', '#ffcf4a', '#ff9a4d'][i % 3]} />
            ))}
            <circle cx={x} cy={y} r="1.1" fill="#fff4c2" />
          </g>
        );
      })}
    </g>
  ),
  body_labcoat: (p) => (
    <OnBody p={p}>
      <path d="M0 64 L45 70 L42 100 H0 Z M100 64 L55 70 L58 100 H100 Z" fill="#f4f6fb" stroke="#c4c9d6" strokeWidth="1" />
      <path d="M45 70 L50 78 L55 70" fill="none" stroke="#c4c9d6" strokeWidth="1" />
      <rect x="62" y="80" width="9" height="7" rx="1" fill="#dfe3ec" />
      <path d="M64.5 80 V75.5" stroke="#3b6fc7" strokeWidth="1.4" strokeLinecap="round" />
    </OnBody>
  ),
  body_chain: () => (
    <g>
      <path d="M31 66 Q50 86 69 66" fill="none" stroke="#e5b33a" strokeWidth="2.2" strokeDasharray="2.2 1.3" />
      <circle cx="50" cy="79" r="5" fill="#e5b33a" stroke="#a37a14" strokeWidth="1" />
      <text x="50" y="81.4" fontSize="6.5" textAnchor="middle" fontWeight="700" fill="#6e5208" fontFamily="'Mercury Sans', Figtree, sans-serif">C</text>
    </g>
  ),
  body_cape: () => (
    <g>
      <path d="M31 50 Q50 58 69 50 L67.5 55.5 Q50 63 32.5 55.5 Z" fill="#9f2232" stroke="#6e1420" strokeWidth="0.9" strokeLinejoin="round" />
      <circle cx="50" cy="57.5" r="2.4" fill="#e5b33a" stroke="#a37a14" strokeWidth="0.8" />
    </g>
  ),
  body_wings: () => <g />,
  body_jetpack: () => (
    <g stroke="#646c7c" strokeWidth="2.6" strokeLinecap="round">
      <path d="M33 54 L29 80" />
      <path d="M67 54 L71 80" />
    </g>
  ),
  body_flames: () => <g />,
};

// ---------------------------------------------------------------------------
// Face: the eyes sit at (43,60) and (57,60)
// ---------------------------------------------------------------------------
const star = (cx: number, cy: number, r: number) => {
  const pts: string[] = [];
  for (let i = 0; i < 10; i++) {
    const a = -Math.PI / 2 + (i * Math.PI) / 5;
    const rr = i % 2 === 0 ? r : r * 0.45;
    pts.push(`${(cx + Math.cos(a) * rr).toFixed(2)},${(cy + Math.sin(a) * rr).toFixed(2)}`);
  }
  return pts.join(' ');
};
const heart = (cx: number, cy: number, s: number) =>
  `M${cx} ${cy + 4.6 * s} L${cx - 5.4 * s} ${cy - 0.6 * s} Q${cx - 7 * s} ${cy - 5.4 * s} ${cx - 3 * s} ${cy - 5.6 * s} Q${cx - 0.8 * s} ${cy - 5.6 * s} ${cx} ${cy - 3 * s} Q${cx + 0.8 * s} ${cy - 5.6 * s} ${cx + 3 * s} ${cy - 5.6 * s} Q${cx + 7 * s} ${cy - 5.4 * s} ${cx + 5.4 * s} ${cy - 0.6 * s} Z`;

export const FACE: Record<string, Art> = {
  face_glasses: () => (
    <g fill="none" stroke={INK} strokeWidth="1.6" strokeLinecap="round">
      <circle cx="43" cy="60" r="6" fill="#ffffff26" />
      <circle cx="57" cy="60" r="6" fill="#ffffff26" />
      <path d="M49 59.5 Q50 58.5 51 59.5 M37 59 L27 57 M63 59 L73 57" />
    </g>
  ),
  face_shades: () => (
    <g>
      <path d="M33.5 55.5 H66.5 V58 Q66 65.5 58.5 65.5 Q52.5 65.5 51.2 59 H48.8 Q47.5 65.5 41.5 65.5 Q34 65.5 33.5 58 Z" fill="#111018" />
      <path d="M36.5 58 H41" stroke="#ffffff" strokeWidth="1.2" strokeLinecap="round" opacity="0.5" />
    </g>
  ),
  face_mustache: () => (
    <path d="M50 69 Q45.5 66 41 68.4 Q38 70 35 68.2 Q37.5 73.6 43 71.6 Q47 70.6 50 70.8 Q53 70.6 57 71.6 Q62.5 73.6 65 68.2 Q62 70 59 68.4 Q54.5 66 50 69 Z" fill="#3b2516" />
  ),
  face_blush: () => (
    <g fill="#ff7aa5" opacity="0.5">
      <ellipse cx="36.5" cy="67" rx="4.2" ry="2.3" />
      <ellipse cx="63.5" cy="67" rx="4.2" ry="2.3" />
    </g>
  ),
  face_goggles: () => (
    <g>
      <path d="M22 60 H78" stroke="#3a3d4d" strokeWidth="3.4" />
      <rect x="35.5" y="53.5" width="14" height="13" rx="5" fill="#7ee8ff73" stroke="#e8a21f" strokeWidth="2" />
      <rect x="50.5" y="53.5" width="14" height="13" rx="5" fill="#7ee8ff73" stroke="#e8a21f" strokeWidth="2" />
    </g>
  ),
  face_star: () => (
    <g fill="#ffcf4a" stroke="#a37a14" strokeWidth="0.9" strokeLinejoin="round">
      <polygon points={star(43, 60, 7)} />
      <polygon points={star(57, 60, 7)} />
    </g>
  ),
  face_heart: () => (
    <g fill="#ff3d7f" stroke="#a3124a" strokeWidth="0.9" strokeLinejoin="round">
      <path d={heart(43, 60, 1)} />
      <path d={heart(57, 60, 1)} />
    </g>
  ),
  face_3d: () => (
    <g>
      <rect x="33" y="54.5" width="34" height="11" rx="2" fill="#f4f6fb" />
      <rect x="35" y="56.5" width="13.5" height="7" rx="1" fill="#ff3b3b" opacity="0.85" />
      <rect x="51.5" y="56.5" width="13.5" height="7" rx="1" fill="#2f8bff" opacity="0.85" />
    </g>
  ),
  face_monocle: () => (
    <g fill="none" stroke="#c99a12" strokeWidth="1.5">
      <circle cx="57" cy="60" r="6.5" fill="#ffffff26" />
      <path d="M62 65 Q67 74 64 84" strokeWidth="0.8" />
    </g>
  ),
  face_eyepatch: () => (
    <g>
      <path d="M24 51 L76 67" stroke="#111018" strokeWidth="1.6" />
      <ellipse cx="43" cy="60" rx="6.8" ry="6" fill="#111018" />
    </g>
  ),
  face_ninja: (p) => (
    <g>
      <OnBody p={p}>
        <path d="M0 51 Q50 46 100 51 V70 Q50 65 0 70 Z M33 56.5 H67 Q69.5 60 67 63.5 H33 Q30.5 60 33 56.5 Z" fill="#1d1d26" fillRule="evenodd" />
      </OnBody>
      <path d="M77 53 L88 49 L86 55 L92 58 L79 59 Z" fill="#1d1d26" />
    </g>
  ),
  face_visor: (p) => (
    <g>
      <defs>
        <linearGradient id={`${p}vis`} x1="0" x2="1">
          <stop offset="0" stopColor="#ff3d9a" />
          <stop offset="1" stopColor="#7ee8ff" />
        </linearGradient>
      </defs>
      <rect x="30" y="54" width="40" height="12" rx="6" fill={`url(#${p}vis)`} stroke="#ffffff" strokeWidth="1" />
      <path d="M35 58 H54" stroke="#ffffff" strokeWidth="1.2" strokeLinecap="round" opacity="0.6" />
    </g>
  ),
  face_laser: () => (
    <g>
      <path d="M43 60 L0 47 L0 52 Z M57 60 L100 47 L100 52 Z" fill="#ff1f3d" opacity="0.8" />
      <circle cx="43" cy="60" r="3.6" fill="#ff1f3d" />
      <circle cx="57" cy="60" r="3.6" fill="#ff1f3d" />
      <circle cx="43" cy="60" r="1.4" fill="#ffffff" />
      <circle cx="57" cy="60" r="1.4" fill="#ffffff" />
    </g>
  ),
};

// ---------------------------------------------------------------------------
// Head: hats sit over the apex, brim around y31
// ---------------------------------------------------------------------------
export const HEAD: Record<string, Art> = {
  head_cap: () => (
    <g strokeLinejoin="round">
      <path d="M34 32 Q34.5 13 50 12.5 Q65.5 13 66 32 Z" fill="#c2414d" stroke="#8c2a35" strokeWidth="1" />
      <path d="M50 32 H79 Q78 37 70 36.5 H50 Z" fill="#9c2a37" />
      <path d="M50 12.5 V32" stroke="#8c2a35" strokeWidth="0.8" />
      <circle cx="50" cy="12.8" r="1.7" fill="#8c2a35" />
    </g>
  ),
  head_beanie: () => (
    <g>
      <path d="M33 33 Q33 12 50 11 Q67 12 67 33 Z" fill="#2f8f84" />
      <rect x="31" y="27.5" width="38" height="8" rx="3" fill="#24736a" />
      <path d="M36 28 V35 M41 28 V35 M46 28 V35 M51 28 V35 M56 28 V35 M61 28 V35 M66 28 V35" stroke="#1d5f57" strokeWidth="0.8" />
      <circle cx="50" cy="9" r="4" fill="#e8ecf3" />
    </g>
  ),
  head_bandana: () => (
    <g>
      <path d="M35 28 Q50 21 65 28 L66.5 34 Q50 27.5 33.5 34 Z" fill="#b5303b" />
      <path d="M65 29.5 L76 25 L73.5 31 L78 36.5 L66 33 Z" fill="#9c2a37" />
      {[40, 46, 52, 58].map((x) => <circle key={x} cx={x} cy={28.2} r="0.9" fill="#ffffff" />)}
    </g>
  ),
  head_party: () => (
    <g>
      <path d="M50 1.5 L39.5 30 H60.5 Z" fill="#e9b949" stroke="#b88c22" strokeWidth="0.8" strokeLinejoin="round" />
      <path d="M45 17 L53 11 M42.5 24 L56 15 M44 29.5 L58.5 21.5" stroke="#c2414d" strokeWidth="2" strokeLinecap="round" />
      <circle cx="50" cy="2.5" r="2.8" fill="#c2414d" />
    </g>
  ),
  head_cat: () => (
    <g strokeLinejoin="round">
      <path d="M37 32 L37.5 12 L47 23 Z M63 32 L62.5 12 L53 23 Z" fill="#3a3d4d" />
      <path d="M39.5 27 L39.8 17.5 L44.5 23 Z M60.5 27 L60.2 17.5 L55.5 23 Z" fill="#f2a6c3" />
    </g>
  ),
  head_headphones: () => (
    <g>
      <path d="M24 52 Q24 13 50 12.5 Q76 13 76 52" fill="none" stroke="#2b2b35" strokeWidth="3.6" />
      <rect x="17" y="44" width="11" height="18" rx="4.5" fill="#d1311c" stroke="#4a2fae" strokeWidth="1" />
      <rect x="72" y="44" width="11" height="18" rx="4.5" fill="#d1311c" stroke="#4a2fae" strokeWidth="1" />
    </g>
  ),
  head_chef: () => (
    <g fill="#ffffff" stroke="#d0d4df" strokeWidth="1">
      <rect x="36" y="23" width="28" height="9" rx="1.5" />
      <circle cx="40.5" cy="18" r="7" />
      <circle cx="59.5" cy="18" r="7" />
      <circle cx="50" cy="13" r="9" />
      <path d="M36 27 H64" stroke="#e4e7ee" />
    </g>
  ),
  head_cowboy: () => (
    <g>
      <ellipse cx="50" cy="32" rx="28" ry="4.5" fill="#8b5a2b" />
      <path d="M38 32 Q37 12 50 14 Q63 12 62 32 Z" fill="#a0692f" />
      <path d="M45 15 Q50 19 55 15" fill="none" stroke="#7a4f23" strokeWidth="1" />
      <rect x="38" y="26" width="24" height="3.5" fill="#5a3a1a" />
    </g>
  ),
  head_flowers: () => (
    <g>
      {([[35, 31, '#ff6b98'], [42, 25.5, '#ffcf4a'], [50, 23.5, '#ff9a4d'], [58, 25.5, '#c084fc'], [65, 31, '#ff6b98']] as const).map(([x, y, c]) => (
        <g key={x}>
          {[0, 72, 144, 216, 288].map((a) => (
            <circle key={a} cx={x + Math.cos((a * Math.PI) / 180) * 2.7} cy={y + Math.sin((a * Math.PI) / 180) * 2.7} r="2.3" fill={c} />
          ))}
          <circle cx={x} cy={y} r="1.6" fill="#fff4c2" />
        </g>
      ))}
    </g>
  ),
  head_bunny: () => (
    <g>
      <ellipse cx="43.5" cy="10" rx="4.6" ry="13" fill="#f4f6fb" transform="rotate(-9 43.5 10)" />
      <ellipse cx="56.5" cy="10" rx="4.6" ry="13" fill="#f4f6fb" transform="rotate(9 56.5 10)" />
      <ellipse cx="43.5" cy="11" rx="2.2" ry="9" fill="#f6bfd5" transform="rotate(-9 43.5 11)" />
      <ellipse cx="56.5" cy="11" rx="2.2" ry="9" fill="#f6bfd5" transform="rotate(9 56.5 11)" />
    </g>
  ),
  head_tophat: () => (
    <g>
      <ellipse cx="50" cy="31" rx="21" ry="3.8" fill="#111018" />
      <rect x="38" y="5" width="24" height="26" rx="2" fill="#1b1a22" />
      <rect x="38" y="23" width="24" height="4" fill="#d1311c" />
    </g>
  ),
  head_wizard: () => (
    <g>
      <path d="M50 0 Q46 14 34 30 H66 Q54 14 50 0 Z" fill="#3b2a9a" />
      <ellipse cx="50" cy="30" rx="22" ry="3.8" fill="#2b1f73" />
      <polygon points={star(46, 18, 3)} fill="#ffcf4a" />
      <circle cx="55" cy="24" r="1.2" fill="#ffcf4a" />
    </g>
  ),
  head_viking: () => (
    <g strokeLinejoin="round">
      <path d="M33 23 Q20 18 21 4 Q27 15 36 17 Z M67 23 Q80 18 79 4 Q73 15 64 17 Z" fill="#f1e8d2" stroke="#bfb08a" strokeWidth="0.9" />
      <path d="M33 34 Q33 12 50 12 Q67 12 67 34 Z" fill="#9aa4b5" stroke="#5a6272" strokeWidth="1" />
      <rect x="48" y="12" width="4" height="22" fill="#7b8495" />
      <path d="M33 30 H67" stroke="#5a6272" strokeWidth="1.2" />
    </g>
  ),
  head_propeller: () => (
    <g>
      <path d="M35 31 Q35 15 50 15 Q65 15 65 31 Z" fill="#ffcf4a" />
      <path d="M35 31 Q35 15 50 15 V31 Z" fill="#c2414d" />
      <rect x="49" y="7" width="2" height="8" fill="#444" />
      <path d="M50 7 Q40 3.5 33 7 Q40 10 50 7 Q60 4 67 7 Q60 10.5 50 7" fill="#3b6fc7" />
    </g>
  ),
  head_grad: () => (
    <g>
      <path d="M38 24 V31 Q50 36 62 31 V24" fill="#26262e" />
      <path d="M50 10 L80 19 L50 28 L20 19 Z" fill="#1b1a22" />
      <path d="M50 19 L72 22 V34" stroke="#e5b33a" strokeWidth="1.2" fill="none" />
      <circle cx="72" cy="35" r="2" fill="#e5b33a" />
    </g>
  ),
  head_crown: () => (
    <g strokeLinejoin="round">
      <path d="M36 31 L34 13 L43 21 L50 8 L57 21 L66 13 L64 31 Z" fill="#e5b33a" stroke="#a37a14" strokeWidth="1" />
      <rect x="36" y="27" width="28" height="4" fill="#cf9e2a" />
      <circle cx="50" cy="23" r="2.2" fill="#c2416b" />
      <circle cx="42" cy="25" r="1.5" fill="#3b6fc7" />
      <circle cx="58" cy="25" r="1.5" fill="#2f9e6f" />
    </g>
  ),
  head_halo: () => (
    <g fill="none">
      <ellipse cx="50" cy="7" rx="14" ry="3.6" stroke="#fff3b0" strokeWidth="3" />
      <ellipse cx="50" cy="7" rx="14" ry="3.6" stroke="#e5b33a" strokeWidth="1" />
    </g>
  ),
  head_horns: () => (
    <g fill="#b5303b" stroke="#6e1420" strokeWidth="0.8" strokeLinejoin="round">
      <path d="M42 25 Q35 17 37 7 Q40 16 46 20 Z" />
      <path d="M58 25 Q65 17 63 7 Q60 16 54 20 Z" />
    </g>
  ),
  head_astronaut: () => (
    <g>
      <circle cx="50" cy="55" r="43" fill="#bfe9ff1a" stroke="#e8eef8" strokeWidth="2.6" />
      <path d="M20 36 Q28 20 44 15" stroke="#ffffff" strokeWidth="2.4" fill="none" strokeLinecap="round" opacity="0.7" />
      <rect x="45" y="9" width="10" height="5" rx="2" fill="#e8eef8" />
    </g>
  ),
  head_atom: (p) => (
    <g>
      <defs>
        <radialGradient id={`${p}nuc`}>
          <stop offset="0" stopColor="#ffffff" />
          <stop offset="1" stopColor="#7ee8ff" />
        </radialGradient>
      </defs>
      {[0, 60, 120].map((r) => (
        <ellipse key={r} cx="50" cy="9" rx="15" ry="4.2" fill="none" stroke="#7ee8ff" strokeWidth="1.4" transform={`rotate(${r} 50 9)`} />
      ))}
      <circle cx="50" cy="9" r="3.2" fill={`url(#${p}nuc)`} />
      <circle cx="65" cy="9" r="1.5" fill="#ffffff" />
    </g>
  ),
};

// ---------------------------------------------------------------------------
// Medals (displayed as badges)
// ---------------------------------------------------------------------------
const MEDAL_STYLE: Record<string, { ribbon: string; disc: string; icon: LucideIcon }> = {
  medal_welcome: { ribbon: '#3b7dd8', disc: '#cfe3ff', icon: Hand },
  medal_first_game: { ribbon: '#22c55e', disc: '#d6f5df', icon: Gamepad2 },
  medal_first_win: { ribbon: '#e0457b', disc: '#fbbf24', icon: Trophy },
  medal_champion: { ribbon: '#e2361f', disc: '#fbbf24', icon: Crown },
  medal_perfect: { ribbon: '#f59e0b', disc: '#fff3b0', icon: Target },
  medal_scholar: { ribbon: '#2f9e8f', disc: '#d2f4ef', icon: BookOpen },
  medal_sharp: { ribbon: '#c8404f', disc: '#ffd6db', icon: Brain },
  medal_collector: { ribbon: '#d65db1', disc: '#fbd7f0', icon: Gift },
  medal_big_spender: { ribbon: '#b8860b', disc: '#fbbf24', icon: Coins },
  medal_streak: { ribbon: '#ef4444', disc: '#ffd8b0', icon: Flame },
  medal_educator: { ribbon: '#c92a16', disc: '#e9e1ff', icon: GraduationCap },
};

export function MedalArt({ id, size = 64 }: { id: string; size?: number }) {
  const s = MEDAL_STYLE[id] ?? { ribbon: '#888', disc: '#ddd', icon: Award };
  const Glyph = s.icon;
  return (
    <svg viewBox="0 0 100 100" width={size} height={size} aria-hidden>
      <path d="M30 4 H48 L42 44 H30 Z" fill={s.ribbon} />
      <path d="M70 4 H52 L58 44 H70 Z" fill={s.ribbon} opacity="0.8" />
      <circle cx="50" cy="64" r="30" fill={s.disc} stroke="#00000033" strokeWidth="2" />
      <circle cx="50" cy="64" r="23" fill="none" stroke="#ffffff99" strokeWidth="1.5" />
      <Glyph x={36} y={50} width={28} height={28} color="#1a1530" strokeWidth={2} />
    </svg>
  );
}

export function hasArt(id: string): boolean {
  return id in BACKGROUNDS || id in HEAD || id in FACE || id in BODY_FRONT || id in BODY_BACK || id in MEDAL_STYLE;
}
