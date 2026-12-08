import { useEffect, useMemo, useRef } from 'react';
import { Link, useNavigate, useParams } from 'react-router';
import { useQuery } from '@tanstack/react-query';
import { supabase } from '@/lib/supabase';
import { useMe } from '@/auth/AuthProvider';
import { Aurora } from '@/components/Aurora';
import { PageLoader } from '@/components/Spinner';
import { ErrorState } from '@/components/EmptyState';
import { friendlyError } from '@/lib/errors';
import { lookFromProfile, type Assignment, type Attempt } from '@/lib/types';
import { modeInfo } from '../catalog';
import { getModule, soloBots } from '../modes';
import { LocalGame } from '../engine/local';
import type { GameCore } from '../engine/core';
import type { CheckResult, PublicQuestion } from '../engine/types';
import { GameBar, Podium, useGameView, Waiting } from '../ui/common';
import { PLAYER_UI } from '../ui/registry';
import { TeamPlay } from './TeamPlay';
import { SubmitSummary, useSubmitAttempt } from './submit';
import { Check } from 'lucide-react';
import { Ico, ModeIcon } from '@/components/icons';

interface Loaded {
  assignment: Assignment;
  attempt: Attempt;
  questions: PublicQuestion[];
  answered: string[];
}

export function PlayAssignmentPage() {
  const { assignmentId } = useParams();
  const data = useQuery({
    queryKey: ['play-assignment', assignmentId],
    staleTime: Infinity,
    gcTime: 0,
    retry: false,
    queryFn: async (): Promise<Loaded> => {
      const a = await supabase.from('ce_assignments').select('*').eq('id', assignmentId!).maybeSingle();
      if (a.error) throw a.error;
      if (!a.data) throw new Error('Assignment not found.');
      const t = await supabase.rpc('ce_start_attempt', { p_assignment: assignmentId! });
      if (t.error) throw t.error;
      const attempt = t.data as Attempt;
      const [q, ans] = await Promise.all([
        supabase.from('ce_questions').select('id, kind, prompt, image_url, choices, time_limit').in('id', attempt.question_order),
        supabase.from('ce_attempt_answers').select('question_id').eq('attempt_id', attempt.id),
      ]);
      if (q.error) throw q.error;
      if (ans.error) throw ans.error;
      const byId = new Map(q.data.map((x) => [x.id, x as PublicQuestion]));
      const questions = attempt.question_order.map((id) => byId.get(id)).filter((x): x is PublicQuestion => !!x);
      if (!questions.length) throw new Error('This assignment has no questions.');
      return { assignment: a.data, attempt, questions, answered: [...new Set(ans.data.map((x) => x.question_id))] };
    },
  });

  return (
    <div className="min-h-[var(--app-h)]">
      <Aurora intensity={0.55} />
      {data.isLoading ? (
        <PageLoader label="Loading your game…" />
      ) : data.error ? (
        <div className="p-6">
          <ErrorState error={friendlyError(data.error)} />
          <div className="text-center"><Link to={`/assignments/${assignmentId}`} className="btn-ghost">Back</Link></div>
        </div>
      ) : data.data!.assignment.play_type === 'team' ? (
        <TeamPlay {...data.data!} />
      ) : (
        <SoloPlay {...data.data!} />
      )}
    </div>
  );
}

function SoloPlay({ assignment, attempt, questions, answered }: Loaded) {
  const me = useMe();
  const navigate = useNavigate();
  const submitter = useSubmitAttempt(attempt.id, assignment.id);
  const scoreRef = useRef(0);
  const settings = (assignment.settings ?? {}) as Record<string, unknown>;

  const game = useMemo(() => {
    const checker = async (_pid: string, qid: string, response: unknown): Promise<CheckResult> => {
      const { data, error } = await supabase.rpc('ce_answer_question', { p_attempt: attempt.id, p_question: qid, p_response: response as never });
      if (error) throw new Error(friendlyError(error));
      const r = data as Record<string, unknown>;
      return {
        correct: !!r.correct,
        correct_choices: (r.correct_choices as number[] | null) ?? null,
        accepted_answers: (r.accepted_answers as string[] | null) ?? null,
        explanation: (r.explanation as string | null) ?? null,
      };
    };
    return new LocalGame({
      module: getModule(assignment.mode),
      me: { id: me.id, name: me.display_name, look: lookFromProfile(me) },
      bots: soloBots(assignment.mode),
      questions,
      settings: { durationMs: 0, goalAnswers: Number(settings.goal_answers ?? 15) },
      checker,
      alreadyAnswered: answered,
      saveKey: `cesium:solo:${attempt.id}`,
      onEnd: (core: GameCore) => {
        const mine = core.standings().find((s) => s.id === me.id);
        scoreRef.current = mine?.score ?? 0;
        void submitter.submit(scoreRef.current);
      },
    });
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [attempt.id]);

  useEffect(() => {
    game.connect();
    return () => game.dispose();
  }, [game]);

  const view = useGameView(game);
  const Mode = PLAYER_UI[assignment.mode];
  const m = modeInfo(assignment.mode);

  return (
    <div className="flex min-h-[var(--app-h)] flex-col">
      <GameBar mode={assignment.mode} title={assignment.title} onLeave={() => navigate(`/assignments/${assignment.id}`)}>
        {view.phase === 'playing' && <span className="hidden rounded-full bg-black/50 px-3 py-1 text-sm font-bold sm:inline"><Ico icon={Check} className="mr-1" />{view.stats.correct}/{view.stats.answered}</span>}
      </GameBar>
      <main className="flex-1 px-3 py-5 sm:px-6">
        {view.phase === 'playing' && Mode ? (
          <Mode view={view} client={game} />
        ) : view.phase === 'ended' ? (
          Object.keys(view.roster).length > 1 ? (
            <Podium standings={view.standings ?? []} roster={view.roster} me={me.id}>
              <SubmitSummary state={submitter} onRetry={() => submitter.submit(scoreRef.current)} assignmentId={assignment.id} />
            </Podium>
          ) : (
            <div className="mx-auto flex max-w-2xl flex-col items-center py-8 text-center">
              <ModeIcon mode={m.id} size={64} className="mx-auto" />
              <h2 className="mt-2 text-4xl font-bold sm:text-5xl">All done!</h2>
              {view.standings?.[0] && <p className="mt-2 text-xl text-white/80">{assignment.mode === 'speedrun' ? 'Your time' : 'Score'}: <b>{view.standings[0].label}</b></p>}
              <SubmitSummary state={submitter} onRetry={() => submitter.submit(scoreRef.current)} assignmentId={assignment.id} />
            </div>
          )
        ) : (
          <Waiting title={m.name} />
        )}
      </main>
    </div>
  );
}
