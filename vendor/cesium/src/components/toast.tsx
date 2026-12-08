import { useSyncExternalStore } from 'react';
import clsx from 'clsx';
import { Coins, X } from 'lucide-react';

export type ToastTone = 'info' | 'success' | 'error' | 'coin';
interface ToastItem {
  id: number;
  text: string;
  tone: ToastTone;
  action?: { label: string; onClick: () => void };
}

let items: ToastItem[] = [];
let nextId = 1;
const listeners = new Set<() => void>();
const emit = () => listeners.forEach((l) => l());

export function toast(text: string, tone: ToastTone = 'info', opts: { ms?: number; action?: ToastItem['action'] } = {}) {
  const id = nextId++;
  items = [...items.slice(-3), { id, text, tone, action: opts.action }];
  emit();
  window.setTimeout(() => dismiss(id), opts.ms ?? (tone === 'error' ? 6000 : 3500));
  return id;
}

export function dismiss(id: number) {
  items = items.filter((t) => t.id !== id);
  emit();
}

export function Toaster() {
  const list = useSyncExternalStore(
    (cb) => {
      listeners.add(cb);
      return () => listeners.delete(cb);
    },
    () => items,
    () => items,
  );
  return (
    <div className="pointer-events-none fixed inset-x-0 bottom-4 z-[100] flex flex-col items-center gap-2 px-4" aria-live="polite">
      {list.map((t) => (
        <div
          key={t.id}
          className={clsx(
            'pointer-events-auto flex max-w-md items-center gap-3 rounded-xl border px-4 py-3 font-semibold shadow-2xl',
            t.tone === 'error' && 'border-red-400 bg-red-950/95 text-red-100',
            t.tone === 'success' && 'border-green-400 bg-green-950/95 text-green-100',
            t.tone === 'info' && 'border-cs-soft bg-panel-2/95 text-white',
            t.tone === 'coin' && 'border-gold bg-yellow-950/95 text-yellow-100',
          )}
          role={t.tone === 'error' ? 'alert' : 'status'}
        >
          {t.tone === 'coin' && <Coins size={18} aria-hidden className="shrink-0" />}
          <span>{t.text}</span>
          {t.action && (
            <button className="btn-primary btn-sm ml-2" onClick={() => { t.action!.onClick(); dismiss(t.id); }}>
              {t.action.label}
            </button>
          )}
          <button className="ml-1 text-white/60 hover:text-white" onClick={() => dismiss(t.id)} aria-label="Dismiss">
            <X size={16} aria-hidden />
          </button>
        </div>
      ))}
    </div>
  );
}
