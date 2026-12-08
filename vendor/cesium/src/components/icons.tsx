import {
  Coins, FileText, Flag, Gamepad2, Gauge, Gem, Landmark, Map as MapIcon, MoveHorizontal, Swords, Factory, Timer, TrendingUp,
  type LucideIcon, type LucideProps,
} from 'lucide-react';
import clsx from 'clsx';

/** One line-icon per game mode (replaces the old emoji). */
export const MODE_ICONS: Record<string, LucideIcon> = {
  stock_rush: TrendingUp,
  head2head: Swords,
  vault: Gem,
  nitro: Gauge,
  tug_of_war: MoveHorizontal,
  tycoon: Factory,
  territory: MapIcon,
  classic: FileText,
  speedrun: Timer,
  nitro_relay: Flag,
  team_vault: Landmark,
};

export function ModeIcon({ mode, className, ...props }: { mode: string } & LucideProps) {
  const I = MODE_ICONS[mode] ?? Gamepad2;
  return <I aria-hidden className={clsx('inline-block shrink-0', className)} strokeWidth={1.75} {...props} />;
}

/** A coin amount: icon + number. */
export function CoinAmount({ value, size = 16, className, signed = false, srLabel = true }: { value: number; size?: number; className?: string; signed?: boolean; srLabel?: boolean }) {
  return (
    <span className={clsx('inline-flex items-center gap-1 tabular-nums', className)}>
      <Coins size={size} aria-hidden strokeWidth={2} />
      {signed && value > 0 ? '+' : ''}
      {value.toLocaleString()}
      {srLabel && <span className="sr-only"> coins</span>}
    </span>
  );
}

/** Small inline icon wrapper with consistent sizing/stroke. */
export function Ico({ icon: I, size = 16, className, ...props }: { icon: LucideIcon } & LucideProps) {
  return <I size={size} aria-hidden strokeWidth={2} className={clsx('inline-block shrink-0 align-[-0.125em]', className)} {...props} />;
}
