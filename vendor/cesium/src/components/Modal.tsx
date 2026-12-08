import { useEffect, useRef, type ReactNode } from 'react';
import { createPortal } from 'react-dom';
import clsx from 'clsx';
import { X } from 'lucide-react';

interface ModalProps {
  open: boolean;
  onClose: () => void;
  children: ReactNode;
  /** "big" is the full-screen rounded panel from the mockups; "card" is a normal dialog. */
  variant?: 'big' | 'card';
  label: string;
  className?: string;
}

export function Modal({ open, onClose, children, variant = 'card', label, className }: ModalProps) {
  const panel = useRef<HTMLDivElement>(null);
  const lastFocus = useRef<HTMLElement | null>(null);
  // keep the latest onClose without re-running the open/close effect on every render
  const closeRef = useRef(onClose);
  closeRef.current = onClose;

  useEffect(() => {
    if (!open) return;
    lastFocus.current = document.activeElement as HTMLElement | null;
    const onKey = (e: KeyboardEvent) => {
      if (e.key === 'Escape') {
        e.stopPropagation();
        closeRef.current();
      }
      if (e.key === 'Tab' && panel.current) {
        const f = panel.current.querySelectorAll<HTMLElement>('button, [href], input, select, textarea, [tabindex]:not([tabindex="-1"])');
        if (!f.length) return;
        const first = f[0]!;
        const last = f[f.length - 1]!;
        if (e.shiftKey && document.activeElement === first) { e.preventDefault(); last.focus(); }
        else if (!e.shiftKey && document.activeElement === last) { e.preventDefault(); first.focus(); }
      }
    };
    document.addEventListener('keydown', onKey);
    const prev = document.body.style.overflow;
    document.body.style.overflow = 'hidden';
    const t = window.setTimeout(() => {
      const p = panel.current;
      // never steal focus from something the user already focused inside the dialog
      if (!p || p.contains(document.activeElement)) return;
      const target =
        p.querySelector<HTMLElement>('[data-autofocus]') ??
        p.querySelector<HTMLElement>('input:not([disabled]), textarea:not([disabled]), select:not([disabled])') ??
        p.querySelector<HTMLElement>('button:not([data-modal-close])') ??
        p.querySelector<HTMLElement>('button');
      target?.focus();
    }, 30);
    return () => {
      document.removeEventListener('keydown', onKey);
      document.body.style.overflow = prev;
      window.clearTimeout(t);
      lastFocus.current?.focus?.();
    };
  }, [open]);

  if (!open) return null;
  return createPortal(
    <div className="fixed inset-0 z-50 flex items-center justify-center p-3 sm:p-6" role="presentation">
      <div className="absolute inset-0 bg-black/70 animate-[fade-up_.2s_ease-out]" onClick={onClose} />
      <div
        ref={panel}
        role="dialog"
        aria-modal="true"
        aria-label={label}
        className={clsx(
          'relative w-full animate-pop overflow-y-auto scrollbar-thin',
          variant === 'big'
            ? 'max-h-[calc(var(--app-h)*0.94)] max-w-[1700px] rounded-2xl border border-white/90 bg-black/85 p-6 sm:rounded-3xl sm:p-12'
            : 'max-h-[calc(var(--app-h)*0.9)] max-w-lg rounded-2xl border border-line/50 bg-panel p-6',
          className,
        )}
      >
        <button onClick={onClose} className="absolute right-5 top-4 z-10 rounded-full p-2 text-2xl text-white/60 hover:bg-white/10 hover:text-white sm:right-8 sm:top-6" aria-label="Close" data-modal-close>
          <X size={22} aria-hidden />
        </button>
        {children}
      </div>
    </div>,
    document.body,
  );
}

export function ConfirmDialog({
  open, title, body, confirmLabel = 'Confirm', danger = false, busy = false, onConfirm, onClose,
}: {
  open: boolean; title: string; body?: ReactNode; confirmLabel?: string; danger?: boolean; busy?: boolean;
  onConfirm: () => void; onClose: () => void;
}) {
  return (
    <Modal open={open} onClose={onClose} label={title}>
      <h2 className="pr-8 text-2xl font-bold">{title}</h2>
      {body && <div className="mt-3 text-white/80">{body}</div>}
      <div className="mt-6 flex justify-end gap-3">
        <button className="btn-ghost" onClick={onClose} disabled={busy}>Cancel</button>
        <button className={danger ? 'btn-danger' : 'btn-primary'} onClick={onConfirm} disabled={busy} data-autofocus>
          {busy ? 'Working…' : confirmLabel}
        </button>
      </div>
    </Modal>
  );
}
