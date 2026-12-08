import { useState, type FormEvent } from 'react';
import { useNavigate } from 'react-router';
import { useQueryClient } from '@tanstack/react-query';
import clsx from 'clsx';
import { Modal } from '@/components/Modal';
import { supabase } from '@/lib/supabase';
import { friendlyError } from '@/lib/errors';
import { toast } from '@/components/toast';
import { play } from '@/lib/sound';
import type { ClassRow } from '@/lib/types';
import { periodLabel } from '@/lib/format';

/** Student: "Enter Class Code — press enter to continue" */
export function JoinClassModal({ open, onClose }: { open: boolean; onClose: () => void }) {
  const [code, setCode] = useState('');
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const qc = useQueryClient();
  const navigate = useNavigate();

  async function submit(e: FormEvent) {
    e.preventDefault();
    const clean = code.replace(/[^A-Za-z0-9]/g, '').toUpperCase();
    if (clean.length !== 6) return setError('Class codes are 6 letters/numbers.');
    setBusy(true);
    setError(null);
    const { data, error: err } = await supabase.rpc('ce_join_class', { p_code: clean });
    setBusy(false);
    if (err) return setError(friendlyError(err));
    play('correct');
    toast(`You joined ${data.name}!`, 'success');
    await qc.invalidateQueries({ queryKey: ['my-classes'] });
    void qc.invalidateQueries({ queryKey: ['profile'] });
    setCode('');
    onClose();
    navigate(`/classes/${data.id}`);
  }

  return (
    <Modal open={open} onClose={onClose} variant="big" label="Enter class code">
      <form onSubmit={submit} className="flex min-h-[calc(var(--app-h)*0.5)] flex-col items-center justify-center gap-2 py-10 text-center">
        <h2 className="text-4xl font-normal sm:text-6xl">Enter Class Code</h2>
        <input
          aria-label="Class code"
          value={code}
          onChange={(e) => { setCode(e.target.value.toUpperCase().slice(0, 8)); setError(null); }}
          className="mt-12 w-full max-w-[680px] border-0 border-b-2 border-white bg-transparent pb-2 text-center text-4xl font-bold tracking-[0.4em] uppercase focus:outline-none sm:text-5xl"
          autoComplete="off"
          autoCapitalize="characters"
          spellCheck={false}
          data-autofocus
          disabled={busy}
        />
        <p className="text-xl text-white/90 sm:text-2xl">{busy ? 'joining…' : 'press enter to continue'}</p>
        {error && <p role="alert" className="mt-4 text-lg text-red-300">{error}</p>}
        <button type="submit" className="sr-only">Join</button>
      </form>
    </Modal>
  );
}

/** Teacher: "Period / Classroom Name / AP/DC class? Y / N — press enter to generate class code" */
export function CreateClassModal({ open, onClose }: { open: boolean; onClose: () => void }) {
  const [period, setPeriod] = useState('');
  const [name, setName] = useState('');
  const [weighted, setWeighted] = useState<boolean | null>(null);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [created, setCreated] = useState<ClassRow | null>(null);
  const qc = useQueryClient();
  const navigate = useNavigate();

  function reset() {
    setPeriod(''); setName(''); setWeighted(null); setError(null); setCreated(null);
  }

  async function submit(e: FormEvent) {
    e.preventDefault();
    if (!period.trim()) return setError('Enter the period (like 3 or B).');
    if (!name.trim()) return setError('Give your classroom a name.');
    if (weighted === null) return setError('Pick Y or N for AP/DC.');
    setBusy(true);
    setError(null);
    const { data, error: err } = await supabase.rpc('ce_create_class', { p_name: name.trim(), p_period: period.trim(), p_weighted: weighted });
    setBusy(false);
    if (err) return setError(friendlyError(err));
    setCreated(data);
    play('correct');
    void qc.invalidateQueries({ queryKey: ['my-classes'] });
  }

  const close = () => { onClose(); window.setTimeout(reset, 200); };

  return (
    <Modal open={open} onClose={close} variant="big" label="Create a class">
      {created ? (
        <div className="flex min-h-[calc(var(--app-h)*0.5)] flex-col items-center justify-center gap-4 text-center">
          <p className="text-2xl text-white/80">Your class code is</p>
          <p className="select-all text-6xl font-bold tracking-[0.25em] text-cs-soft sm:text-8xl">{created.code}</p>
          <p className="max-w-xl text-lg text-white/70">Share it with your {periodLabel(created.period)} period students. They enter it under “Add a class”.</p>
          <div className="mt-4 flex flex-wrap justify-center gap-3">
            <button className="btn-ghost" onClick={() => { void navigator.clipboard?.writeText(created.code); toast('Code copied', 'success'); }}>Copy code</button>
            <button className="btn-primary" onClick={() => { close(); navigate(`/classes/${created.id}`); }} data-autofocus>Go to class</button>
          </div>
        </div>
      ) : (
        <form
          onSubmit={submit}
          onKeyDown={(e) => {
            // "press enter to generate class code" works even when the Y/N buttons have focus
            if (e.key === 'Enter' && (e.target as HTMLElement).tagName === 'BUTTON') {
              e.preventDefault();
              e.currentTarget.requestSubmit();
            }
          }}
          className="flex min-h-[calc(var(--app-h)*0.5)] flex-col gap-10 pt-6 sm:gap-14 sm:pl-6"
        >
          <label className="flex flex-wrap items-end gap-4 text-3xl sm:text-5xl">
            <span>Period:</span>
            <input className="field-dotted w-40 text-3xl sm:w-64 sm:text-4xl" value={period} onChange={(e) => setPeriod(e.target.value.slice(0, 12))} data-autofocus aria-label="Period" />
          </label>
          <label className="flex flex-wrap items-end gap-4 text-3xl sm:text-5xl">
            <span>Classroom Name:</span>
            <input className="field-dotted w-full max-w-md text-3xl sm:text-4xl" value={name} onChange={(e) => setName(e.target.value.slice(0, 60))} aria-label="Classroom name" />
          </label>
          <div className="flex flex-wrap items-center gap-6 text-3xl sm:text-5xl" role="radiogroup" aria-label="AP or dual credit class">
            <span>AP/DC class?</span>
            <span className="flex items-center gap-4 font-bold">
              <button type="button" role="radio" aria-checked={weighted === true} onClick={() => setWeighted(true)} className={clsx('rounded-xl px-3 transition', weighted === true ? 'bg-cs text-white' : 'hover:text-cs-soft')}>Y</button>
              <span>/</span>
              <button type="button" role="radio" aria-checked={weighted === false} onClick={() => setWeighted(false)} className={clsx('rounded-xl px-3 transition', weighted === false ? 'bg-cs text-white' : 'hover:text-cs-soft')}>N</button>
            </span>
          </div>
          <div className="-mt-6">
            <p className="text-xl sm:text-2xl">{busy ? 'generating…' : 'press enter to generate class code'}</p>
            {error && <p role="alert" className="mt-3 text-lg text-red-300">{error}</p>}
            <button type="submit" className="btn-primary mt-6 sm:hidden">Generate code</button>
            <button type="submit" className="sr-only">Generate class code</button>
          </div>
        </form>
      )}
    </Modal>
  );
}
