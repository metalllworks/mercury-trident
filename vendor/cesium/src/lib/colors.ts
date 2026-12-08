export const CLASS_PALETTE = [
  '#c92a16', '#d65db1', '#2f9e8f', '#e07a2e', '#3b7dd8',
  '#c8404f', '#e85a3c', '#4c9a2a', '#b8860b', '#0f8fb3',
] as const;

/**
 * Every class gets a different color for this viewer. Classes keep their stored color
 * when it isn't already taken; collisions get the next unused palette color.
 * Stable: depends only on creation order.
 */
export function assignClassColors<T extends { id: string; color: string; created_at: string }>(classes: T[]): Map<string, string> {
  const sorted = [...classes].sort((a, b) => a.created_at.localeCompare(b.created_at) || a.id.localeCompare(b.id));
  const used = new Set<string>();
  const out = new Map<string, string>();
  for (const c of sorted) {
    const want = c.color.toLowerCase();
    if (!used.has(want)) {
      used.add(want);
      out.set(c.id, want);
      continue;
    }
    const free = CLASS_PALETTE.find((p) => !used.has(p));
    const pick = free ?? shade(want, (used.size % 5) * 12 - 24);
    used.add(pick);
    out.set(c.id, pick);
  }
  return out;
}

/** Lighten (+) or darken (-) a hex color by percent. */
export function shade(hex: string, percent: number): string {
  const n = parseInt(hex.replace('#', ''), 16);
  const r = (n >> 16) & 255;
  const g = (n >> 8) & 255;
  const b = n & 255;
  const f = (c: number) => Math.max(0, Math.min(255, Math.round(c + (percent / 100) * (percent > 0 ? 255 - c : c))));
  return `#${[f(r), f(g), f(b)].map((x) => x.toString(16).padStart(2, '0')).join('')}`;
}

export function withAlpha(hex: string, alpha: number): string {
  const n = parseInt(hex.replace('#', ''), 16);
  return `rgba(${(n >> 16) & 255}, ${(n >> 8) & 255}, ${n & 255}, ${alpha})`;
}

/** Readable text color on top of a background. */
export function onColor(hex: string): string {
  const n = parseInt(hex.replace('#', ''), 16);
  const r = (n >> 16) & 255;
  const g = (n >> 8) & 255;
  const b = n & 255;
  return (r * 299 + g * 587 + b * 114) / 1000 > 160 ? '#000000' : '#ffffff';
}

export const PLAYER_COLORS = [
  '#e2361f', '#ff5d8f', '#22c55e', '#f59e0b', '#38bdf8', '#ef4444', '#a3e635', '#e879f9',
  '#14b8a6', '#fb923c', '#60a5fa', '#facc15', '#c084fc', '#4ade80', '#f472b6', '#2dd4bf',
  '#fca5a5', '#93c5fd', '#fde047', '#86efac', '#d8b4fe', '#fdba74', '#67e8f9', '#bef264',
];
