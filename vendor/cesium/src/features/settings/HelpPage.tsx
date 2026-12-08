import { useState, type ReactNode } from 'react';
import { Link } from 'react-router';
import { useAuth } from '@/auth/AuthProvider';
import { LIVE_MODES, SOLO_MODES, TEAM_MODES, modeInfo } from '@/games/catalog';
import { Footer } from '@/components/Layout';
import { ModeIcon } from '@/components/icons';

function Q({ q, children }: { q: string; children: ReactNode }) {
  const [open, setOpen] = useState(false);
  return (
    <div className="border-b border-white/10">
      <button className="flex w-full items-center justify-between gap-4 py-3 text-left text-lg font-semibold" onClick={() => setOpen((o) => !o)} aria-expanded={open}>
        {q}
        <span className="text-2xl text-white/50" aria-hidden>{open ? '−' : '+'}</span>
      </button>
      {open && <div className="pb-4 text-white/80 [&_p]:mt-2">{children}</div>}
    </div>
  );
}

export function HelpPage() {
  const { isTeacher } = useAuth();
  return (
    <div className="lg:flex lg:h-full lg:flex-col">
      <h1 className="text-4xl font-bold sm:text-5xl">Help</h1>
      <p className="mt-2 text-lg text-white/70">Your classes, games and grades in one place.</p>

      <div className="mt-8 grid gap-10 lg:mt-5 lg:min-h-0 lg:flex-1 lg:grid-cols-[1fr_380px] lg:*:min-h-0 lg:*:overflow-y-auto lg:*:pr-2">
        <div>
          {isTeacher ? (
            <>
              <h2 className="text-2xl font-bold">For teachers</h2>
              <Q q="How do I set up a class?">
                <p>On Home, press <b>+ Add a class</b>, enter the period, the classroom name and whether it’s AP/Dual Credit, then press Enter. You’ll get a 6-character class code to share with students.</p>
                <p>Each class gets its own color automatically. You can change the color, art, banner, chat rules and grading categories under the class’s <b>Settings</b> tab.</p>
              </Q>
              <Q q="How do live games work without a code?">
                <p>When you open a Live Play game, everyone in that class period is automatically on the roster. Students see a banner wherever they are in Cinnabar (and on <b>Join an Activity</b>) and tap it to join. You press <b>Start</b> when you’re ready.</p>
                <p>Your browser runs the game, so keep the host tab open on your projector. If you refresh, the game picks up where it left off.</p>
              </Q>
              <Q q="What’s the difference between Live, Team and Solo Play?">
                <p><b>Live Play</b>: the whole class plays together, right now. Optionally graded on accuracy.</p>
                <p><b>Team Play</b>: students are split into equal teams automatically. Each student plays on their own time; their correct answers power their team. Each student is graded on their own first-try accuracy.</p>
                <p><b>Solo Play</b>: a self-paced game assignment, graded on first-try accuracy. Replays can raise the grade (best try counts) unless you limit attempts.</p>
              </Q>
              <Q q="How are grades calculated?">
                <p>Like Skyward: each assignment belongs to a weighted category (Daily Work 30%, Practice 20%, Quizzes 20%, Tests 30% by default). Category percents are averaged by weight. If a category has no grades yet, the others are re-weighted.</p>
                <p>Work that is past due with no submission counts as <b>Missing (0)</b>. Excused work doesn’t count. Typing a score in the gradebook overrides the automatic one. Clear it to go back to automatic.</p>
                <p>Quarters roll up into semesters (S1 = Q1+Q2, S2 = Q3+Q4) and the year. AP/DC classes add +1.0 to weighted GPA for C- or better.</p>
              </Q>
              <Q q="How do I build questions fast?">
                <p>In the Set Builder, use <b>Bulk import</b> and paste one question per line: <code>Question | correct | wrong | wrong</code>, <code>Statement | true</code> or <code>Question | =typed answer</code>. You can paste straight from a spreadsheet too.</p>
                <p>You can also copy any set from the <b>Public library</b> and edit your copy.</p>
              </Q>
              <Q q="How do I keep things safe?">
                <p>Chat and posts are profanity-filtered automatically, and you can add your own blocked words per class. Students can report messages, and reports land in <Link className="nav-link" to="/moderation">Moderation</Link> where you can remove content, mute students, or remove them from the class. Everything is logged.</p>
              </Q>
            </>
          ) : (
            <>
              <h2 className="text-2xl font-bold">For students</h2>
              <Q q="How do I join my class?">
                <p>Ask your teacher for the 6-character class code. On Home, press <b>+ Add a class</b>, type the code and press Enter.</p>
              </Q>
              <Q q="How do I join a live game?">
                <p>You don’t need a code. When your teacher starts a game in your class, a banner pops up anywhere in Cinnabar. Tap it. You can also find it under <Link className="nav-link" to="/join">Join an Activity</Link>.</p>
              </Q>
              <Q q="How do I earn coins?">
                <p>Finish assignments (the first time earns the most), play live games (placing higher earns more), and claim your daily reward on Home. Streaks give bonus coins.</p>
                <p>Spend coins in the <Link className="nav-link" to="/shop">Shop</Link> on capsules and items, then equip them in <Link className="nav-link" to="/stuff">My Stuff</Link>.</p>
              </Q>
              <Q q="How is my grade decided?">
                <p>Only your <b>first try</b> at each question counts toward your grade. Games repeat questions you miss so you can learn them, but those repeats don’t lower your grade. If replays are allowed, your best attempt counts.</p>
              </Q>
              <Q q="Someone is being mean in chat.">
                <p>Hover or tap their message and press <b>Report</b>. Only your teacher sees reports.</p>
              </Q>
            </>
          )}
          <Q q="Something isn’t working.">
            <p>Try reloading the page. In live games your progress is safe if you reconnect. If a problem keeps happening, tell your teacher or your school’s Cinnabar admin.</p>
          </Q>
        </div>
        <aside className="card p-5">
          <h2 className="text-xl font-bold">Game modes</h2>
          {[['Live Play', LIVE_MODES], ['Team Play', TEAM_MODES], ['Solo Play', SOLO_MODES]].map(([label, ids]) => (
            <div key={label as string} className="mt-4">
              <p className="text-sm font-bold text-white/50">{label as string}</p>
              <ul className="mt-1 space-y-1">
                {(ids as string[]).map((id) => {
                  const m = modeInfo(id);
                  return <li key={id}><ModeIcon mode={id} size={16} className="mr-1 align-[-0.15em]" /> <b>{m.name}</b> <span className="text-sm text-white/60">— {m.tagline}</span></li>;
                })}
              </ul>
            </div>
          ))}
        </aside>
      </div>
      <Footer />
    </div>
  );
}
