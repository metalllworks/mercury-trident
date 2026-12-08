import { useCallback, useRef, useState } from 'react';
import { Link } from 'react-router';
import { useQueryClient } from '@tanstack/react-query';
import { supabase } from '@/lib/supabase';
import { friendlyError } from '@/lib/errors';
import { toast } from '@/components/toast';
import { play } from '@/lib/sound';
import { MedalArt } from '@/features/avatar/art';
import { pct } from '@/lib/format';
import { CoinAmount } from '@/components/icons';

export interface SubmitResult {
  percent: number;
  points: number | null;
  points_possible: number;
  correct: number;
  total: number;
  coins: number;
  is_late: boolean;
  medals: string[];
}

export function useSubmitAttempt(attemptId: string, assignmentId: string) {
  const qc = useQueryClient();
  const [state, setState] = useState<{ status: 'idle' | 'saving' | 'saved' | 'error'; result?: SubmitResult; error?: string }>({ status: 'idle' });
  const submitting = useRef(false);
  const submit = useCallback(async (gameScore: number) => {
    if (submitting.current) return;
    submitting.current = true;
    setState({ status: 'saving' });
    const { data, error } = await supabase.rpc('ce_submit_attempt', { p_attempt: attemptId, p_game_score: Math.max(0, Math.round(gameScore)) });
    submitting.current = false;
    if (error) {
      if (/Already submitted/i.test(error.message)) {
        setState({ status: 'saved' });
        return;
      }
      setState({ status: 'error', error: friendlyError(error) });
      return;
    }
    const r = data as unknown as SubmitResult;
    setState({ status: 'saved', result: r });
    if (r.coins > 0) {
      play('coin');
      toast(`+${r.coins} coins!`, 'coin');
    }
    void qc.invalidateQueries({ queryKey: ['profile'] });
    void qc.invalidateQueries({ queryKey: ['my-attempts'] });
    void qc.invalidateQueries({ queryKey: ['assignment', assignmentId] });
  }, [attemptId, assignmentId, qc]);
  return { ...state, submit };
}

export function SubmitSummary({ state, onRetry, assignmentId }: { state: ReturnType<typeof useSubmitAttempt>; onRetry: () => void; assignmentId: string }) {
  return (
    <div className="mt-8 w-full rounded-xl border border-white/20 bg-black/60 p-6 text-center">
      {state.status === 'saving' && <p className="text-lg">Turning it in…</p>}
      {state.status === 'error' && (
        <>
          <p className="text-red-300">{state.error}</p>
          <button className="btn-primary mt-3" onClick={onRetry}>Try again</button>
        </>
      )}
      {state.status === 'saved' && state.result && (
        <>
          <p className="text-sm font-bold text-white/60">Your grade</p>
          <p className="text-6xl font-bold text-cs-soft">{pct(state.result.percent)}</p>
          <p className="mt-1 text-white/80">
            {state.result.correct} of {state.result.total} right on the first try
            {state.result.points !== null && `, ${state.result.points} / ${state.result.points_possible} pts`}
            {state.result.is_late && ', turned in late'}
          </p>
          {state.result.coins > 0 && <p className="mt-3 text-2xl font-bold text-gold"><CoinAmount value={state.result.coins} size={22} signed srLabel={false} /> coins</p>}
          {state.result.medals.length > 0 && (
            <div className="mt-4 flex flex-col items-center gap-2">
              <p className="font-bold">New medal{state.result.medals.length > 1 ? 's' : ''}!</p>
              <div className="flex gap-3">{state.result.medals.map((m) => <MedalArt key={m} id={m} size={72} />)}</div>
            </div>
          )}
        </>
      )}
      {state.status === 'saved' && !state.result && <p>Already turned in.</p>}
      <div className="mt-5 flex justify-center gap-3">
        <Link to={`/assignments/${assignmentId}`} className="btn-ghost">Details</Link>
        <Link to="/" className="btn-primary">Home</Link>
      </div>
    </div>
  );
}

