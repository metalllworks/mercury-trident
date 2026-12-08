import { useEffect, useRef, useState } from 'react';
import clsx from 'clsx';
import {
  ArrowLeftRight, Ban, Banknote, ChevronsUp, CircleArrowUp, Coins, HandCoins, Info, PiggyBank, ShieldAlert, Terminal, TrendingDown,
  TrendingUp, X, type LucideIcon,
} from 'lucide-react';
import type { Ticket, StockResult } from '../modes/stockRush';
import type { VaultOutcome } from '../modes/vault';

export interface RevealLook {
  icon: LucideIcon;
  /** text colour + soft background for the icon disc */
  tone: 'gold' | 'green' | 'red' | 'blue' | 'violet' | 'grey';
}

const TONES: Record<RevealLook['tone'], { disc: string; text: string }> = {
  gold: { disc: 'bg-amber-400 text-amber-950', text: 'text-amber-300' },
  green: { disc: 'bg-emerald-400 text-emerald-950', text: 'text-emerald-300' },
  red: { disc: 'bg-rose-500 text-white', text: 'text-rose-300' },
  blue: { disc: 'bg-sky-400 text-sky-950', text: 'text-sky-300' },
  violet: { disc: 'bg-red-400 text-red-950', text: 'text-red-200' },
  grey: { disc: 'bg-white/20 text-white', text: 'text-white/70' },
};

export function vaultLook(o: VaultOutcome): RevealLook {
  switch (o.kind) {
    case 'gold': return { icon: Coins, tone: 'gold' };
    case 'boost': return { icon: TrendingUp, tone: 'green' };
    case 'double': return { icon: ChevronsUp, tone: 'violet' };
    case 'steal': return { icon: HandCoins, tone: 'blue' };
    case 'swap': return { icon: ArrowLeftRight, tone: 'blue' };
    case 'lose': return { icon: TrendingDown, tone: 'red' };
    case 'nothing': return { icon: Ban, tone: 'grey' };
  }
}

export function ticketLook(t: Ticket): RevealLook {
  switch (t.kind) {
    case 'cash': return { icon: Banknote, tone: 'green' };
    case 'mult': return { icon: TrendingUp, tone: 'violet' };
    case 'dividend': return { icon: PiggyBank, tone: 'gold' };
    case 'upgrade': return { icon: CircleArrowUp, tone: 'blue' };
    case 'hack': return { icon: Terminal, tone: 'red' };
  }
}

export function stockResultLook(r: StockResult): RevealLook {
  switch (r.kind) {
    case 'cash': return { icon: Banknote, tone: 'green' };
    case 'mult': return { icon: TrendingUp, tone: 'violet' };
    case 'dividend': return { icon: PiggyBank, tone: 'gold' };
    case 'upgrade': return { icon: CircleArrowUp, tone: 'blue' };
    case 'hack_ok': return { icon: Terminal, tone: 'green' };
    case 'hack_fail': return { icon: ShieldAlert, tone: 'red' };
    case 'miss': return { icon: X, tone: 'red' };
    case 'info': return { icon: Info, tone: 'grey' };
  }
}

/** Icon in a solid disc, like the prize icons in Blooket. */
export function RevealIcon({ look, size = 'md' }: { look: RevealLook; size?: 'sm' | 'md' | 'lg' }) {
  const I = look.icon;
  const px = size === 'lg' ? 64 : size === 'md' ? 40 : 24;
  return (
    <span className={clsx('inline-flex shrink-0 items-center justify-center rounded-full', TONES[look.tone].disc, size === 'lg' ? 'h-28 w-28' : size === 'md' ? 'h-16 w-16' : 'h-10 w-10')}>
      <I size={px} strokeWidth={2.2} aria-hidden />
    </span>
  );
}

/** The big result card shown after a choice: icon + headline. */
export function RevealCard({ look, title, sub }: { look: RevealLook; title: string; sub?: string }) {
  return (
    <div className="flex min-h-[320px] w-full flex-col items-center justify-center gap-4 rounded-xl border border-white/15 bg-black/70 p-6 text-center animate-pop" role="status" aria-live="polite">
      <RevealIcon look={look} size="lg" />
      <p className={clsx('text-4xl font-bold', TONES[look.tone].text)}>{title}</p>
      {sub && <p className="text-lg text-white/70">{sub}</p>}
    </div>
  );
}

/** True for `ms` after `key` changes to a new non-null value. */
export function useFlash(key: string | null, ms: number): boolean {
  const [on, setOn] = useState(false);
  const last = useRef<string | null>(key);
  useEffect(() => {
    if (!key || key === last.current) {
      last.current = key;
      return;
    }
    last.current = key;
    setOn(true);
    const t = window.setTimeout(() => setOn(false), ms);
    return () => window.clearTimeout(t);
  }, [key, ms]);
  return on;
}
