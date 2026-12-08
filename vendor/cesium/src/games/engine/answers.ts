import type { AnswerResponse, CheckResult, QuestionKeyData } from './types';

/** Mirrors public.normalize_answer() in the database. */
export function normalizeAnswer(s: string | null | undefined): string {
  return (s ?? '')
    .trim()
    .toLowerCase()
    .replace(/\s+/g, ' ')
    .replace(/^[\p{P}\p{S} ]+|[\p{P}\p{S} ]+$/gu, '');
}

/** Local answer check (Live Play host has the keys). Mirrors public._check_answer(). */
export function checkAnswer(kind: string, key: QuestionKeyData, response: AnswerResponse): CheckResult {
  let correct = false;
  if (kind === 'mc' || kind === 'tf') {
    const choice = 'choice' in response ? Number(response.choice) : NaN;
    correct = Number.isInteger(choice) && key.correct_choices.includes(choice);
  } else {
    const given = normalizeAnswer('text' in response ? response.text : '');
    correct = given !== '' && key.accepted_answers.some((a) => normalizeAnswer(a) === given);
  }
  return {
    correct,
    correct_choices: key.correct_choices,
    accepted_answers: key.accepted_answers,
    explanation: key.explanation || null,
  };
}

export function isValidResponse(r: unknown): r is AnswerResponse {
  if (!r || typeof r !== 'object') return false;
  const o = r as Record<string, unknown>;
  if ('choice' in o) return Number.isInteger(o.choice) && (o.choice as number) >= 0 && (o.choice as number) < 10;
  if ('text' in o) return typeof o.text === 'string' && o.text.length <= 300;
  return false;
}
