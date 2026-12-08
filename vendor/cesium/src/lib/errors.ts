/** Turns Supabase / Postgres / network errors into short, human sentences. */
export function friendlyError(err: unknown): string {
  if (!err) return 'Something went wrong.';
  const anyErr = err as { message?: string; code?: string; details?: string; error_description?: string };
  const msg = anyErr.message ?? anyErr.error_description ?? (typeof err === 'string' ? err : '');
  const code = anyErr.code ?? '';

  if (/Failed to fetch|NetworkError|Load failed/i.test(msg)) {
    return "Can't reach the server. Check your internet connection and try again.";
  }
  if (/Invalid login credentials/i.test(msg)) return 'Wrong email or password.';
  if (/Email not confirmed/i.test(msg)) return 'This account has not been activated yet. Ask your teacher or the site admin for help.';
  if (/User already registered/i.test(msg)) return 'An account with that email already exists. Try logging in.';
  if (/Invalid teacher access code/i.test(msg) || /Database error saving new user/i.test(msg)) {
    return 'That teacher access code is not right. Ask your school admin for it.';
  }
  if (/Password should be at least/i.test(msg)) return 'Your password needs at least 8 characters.';
  if (/rate limit/i.test(msg)) return 'Too many tries. Wait a minute and try again.';
  if (code === '23505' || /duplicate key/i.test(msg)) {
    if (/live_sessions_one_active/.test(msg)) return 'This class already has a live game going.';
    return 'That already exists.';
  }
  if (code === '42501' || /permission denied|row-level security/i.test(msg)) {
    return "You don't have permission to do that.";
  }
  if (code === '23503' && /question_sets/.test(msg)) {
    return 'This set is used by an assignment, so it can’t be deleted. Delete the assignment first.';
  }
  if (code === '23514' || /violates check constraint/i.test(msg)) {
    return 'Some of that information isn’t valid. Check the fields and try again.';
  }
  if (code === 'P0001' || code === 'P0002' || code === '28000') return msg;
  if (msg && msg.length < 160 && !/^[A-Z_]+$/.test(msg)) return msg;
  return 'Something went wrong. Please try again.';
}
