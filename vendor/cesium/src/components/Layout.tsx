import { useEffect, useMemo, useState, type ReactNode } from 'react';
import { Link, NavLink, Outlet, useLocation, useNavigate } from 'react-router';
import clsx from 'clsx';
import { useAuth } from '@/auth/AuthProvider';
import { Logo } from './Logo';
import { Aurora } from './Aurora';
import { useLiveSessions, useMyClasses } from '@/lib/queries';
import { setPrefs, usePrefs } from '@/lib/prefs';
import { modeInfo } from '@/games/catalog';
import { play } from '@/lib/sound';
import { Menu, X } from 'lucide-react';
import { CoinAmount, Ico } from '@/components/icons';

function SideLink({ to, children, end, small, onNavigate }: { to: string; children: ReactNode; end?: boolean; small?: boolean; onNavigate?: () => void }) {
  return (
    <NavLink
      to={to}
      end={end}
      onClick={onNavigate}
      className={({ isActive }) =>
        clsx(
          'nav-link block text-center leading-tight',
          small ? 'text-[15px]' : 'text-[22px]',
          isActive && (small ? 'text-[24px] font-bold' : 'text-[32px] font-bold'),
        )
      }
    >
      {children}
    </NavLink>
  );
}

function Caret({ open, onClick, label }: { open: boolean; onClick: () => void; label: string }) {
  return (
    <button onClick={onClick} className="mx-auto block px-3 text-lg leading-none text-white/90 hover:text-cs-soft" aria-expanded={open} aria-label={`${open ? 'Collapse' : 'Expand'} ${label}`}>
      {open ? 'v' : '^'}
    </button>
  );
}

const Dots = () => <div className="dotted-h mx-auto my-5 w-[85%]" />;

export function Sidebar({ onNavigate }: { onNavigate?: () => void }) {
  const { profile, signOut, isTeacher, isAdmin } = useAuth();
  const prefs = usePrefs();
  const classes = useMyClasses();
  const navigate = useNavigate();
  const recent = classes.data?.[0];
  const overviewTo = recent ? `/classes/${recent.id}` : '/classes';
  const loc = useLocation();
  const inClassPage = /^\/classes\/[^/]+/.test(loc.pathname);

  return (
    <nav className="flex h-full flex-col items-center gap-1.5 px-3 pb-6 pt-6" aria-label="Main">
      <Link to="/" onClick={onNavigate} className="mb-4" aria-label="Home">
        <Logo size={118} />
      </Link>
      <SideLink to="/" end onNavigate={onNavigate}>Home</SideLink>
      {isTeacher ? (
        <SideLink to="/make" onNavigate={onNavigate}>Make an Activity</SideLink>
      ) : (
        <SideLink to="/join" onNavigate={onNavigate}>Join an Activity</SideLink>
      )}
      <SideLink to="/chat" onNavigate={onNavigate}>Chat</SideLink>
      <SideLink to="/classes" onNavigate={onNavigate}>Classes</SideLink>
      <Caret open={prefs.sidebarClasses} onClick={() => setPrefs({ sidebarClasses: !prefs.sidebarClasses })} label="classes menu" />
      {prefs.sidebarClasses && (
        <div className="flex flex-col items-center gap-1">
          <SideLink to="/classes" end small onNavigate={onNavigate}>Class List</SideLink>
          <NavLink
            to={overviewTo}
            onClick={onNavigate}
            className={clsx('nav-link block text-center text-[15px] leading-tight', inClassPage && 'text-[24px] font-bold')}
          >
            Overview
          </NavLink>
          {!isTeacher && <SideLink to="/scheduled" small onNavigate={onNavigate}>Scheduled</SideLink>}
          <SideLink to="/grades" small onNavigate={onNavigate}>{isTeacher ? 'Gradebook' : 'Grades'}</SideLink>
          {isTeacher && <SideLink to="/sets" small onNavigate={onNavigate}>My Sets</SideLink>}
        </div>
      )}
      <Dots />
      {!isTeacher && <SideLink to="/shop" onNavigate={onNavigate}>Shop</SideLink>}
      <SideLink to="/profile" onNavigate={onNavigate}>Profile</SideLink>
      {isTeacher ? (
        <SideLink to="/moderation" onNavigate={onNavigate}>Moderation</SideLink>
      ) : (
        <>
          <SideLink to="/stuff" end onNavigate={onNavigate}>My Stuff</SideLink>
          <Caret open={prefs.sidebarStuff} onClick={() => setPrefs({ sidebarStuff: !prefs.sidebarStuff })} label="my stuff menu" />
          {prefs.sidebarStuff && (
            <div className="flex flex-col items-center gap-1">
              <SideLink to="/stuff/clothes" small onNavigate={onNavigate}>Clothes</SideLink>
              <SideLink to="/stuff/backgrounds" small onNavigate={onNavigate}>Backgrounds</SideLink>
              <SideLink to="/stuff/medals" small onNavigate={onNavigate}>Medals</SideLink>
            </div>
          )}
        </>
      )}
      <Dots />
      {isAdmin && <SideLink to="/admin" onNavigate={onNavigate}>Admin</SideLink>}
      <SideLink to="/settings" onNavigate={onNavigate}>Settings</SideLink>
      <SideLink to="/help" onNavigate={onNavigate}>Help</SideLink>
      <div className="mt-auto pt-8">
        <button
          className="nav-link text-[22px]"
          onClick={async () => {
            onNavigate?.();
            await signOut();
            navigate('/login');
          }}
        >
          Log Out
        </button>
        {profile && !isTeacher && (
          <div className="mt-3 text-center text-sm text-gold" title="Your coins">
            <CoinAmount value={profile.coins} />
          </div>
        )}
      </div>
    </nav>
  );
}

/** Students get a banner whenever a live game is open in one of their classes. */
function LiveBanner() {
  const { isTeacher } = useAuth();
  const classes = useMyClasses();
  const ids = useMemo(() => classes.data?.map((c) => c.id), [classes.data]);
  const live = useLiveSessions(isTeacher ? undefined : ids);
  const loc = useLocation();
  const active = live.data?.find((s) => s.status === 'lobby' || s.status === 'running');
  const [seen, setSeen] = useState<string | null>(null);

  useEffect(() => {
    if (active && seen !== active.id) {
      setSeen(active.id);
      play('alert');
    }
  }, [active, seen]);

  if (isTeacher || !active || loc.pathname.startsWith('/play/live')) return null;
  const cls = classes.data?.find((c) => c.id === active.class_id);
  const m = modeInfo(active.mode);
  return (
    <Link
      to={`/play/live/${active.id}`}
      className="sticky top-0 z-30 flex items-center justify-center gap-3 px-4 py-3 text-center font-semibold text-white"
      style={{ background: m.color }}
    >
      <span className="relative flex h-3 w-3">
        <span className="absolute inline-flex h-full w-full animate-ping rounded-full bg-white opacity-75" />
        <span className="relative inline-flex h-3 w-3 rounded-full bg-white" />
      </span>
      <span>
        Live now: {cls?.teacher_name ?? 'Your teacher'} started {m.name}
        {cls ? ` in ${cls.name}` : ''}. You’re already in, tap to play.
      </span>
    </Link>
  );
}

export function Footer() {
  return (
    <footer className="mt-6">
      <div className="dotted-h" />
      <p className="py-3 text-base text-white/80 sm:text-lg"></p>
    </footer>
  );
}

export function AppLayout() {
  const [drawer, setDrawer] = useState(false);
  const loc = useLocation();
  useEffect(() => setDrawer(false), [loc.pathname]);

  return (
    <div className="min-h-[var(--app-h)] lg:flex lg:h-[var(--app-h)] lg:overflow-hidden">
      <Aurora />
      {/* Desktop sidebar */}
      <aside className="relative z-20 hidden h-full w-[240px] shrink-0 overflow-y-auto border-r border-line/80 bg-black/95 scrollbar-thin lg:block">
        <Sidebar />
      </aside>

      {/* Mobile top bar + drawer */}
      <div className="sticky top-0 z-30 flex items-center justify-between border-b border-line/40 bg-black/90 px-4 py-2 lg:hidden">
        <Link to="/" className="flex items-center gap-2" aria-label="Home">
          <Logo size={40} withCopyright={false} />
          <span className="text-xl font-bold">Play</span>
        </Link>
        <button className="rounded-lg border-2 border-white/60 px-3 py-1.5 font-bold" onClick={() => setDrawer(true)} aria-label="Open menu" aria-expanded={drawer}>
          <Ico icon={Menu} size={18} className="mr-1" />Menu
        </button>
      </div>
      {drawer && (
        <div className="fixed inset-0 z-40 lg:hidden" role="dialog" aria-modal="true" aria-label="Menu">
          <div className="absolute inset-0 bg-black/70" onClick={() => setDrawer(false)} />
          <div className="absolute inset-y-0 left-0 w-[260px] overflow-y-auto border-r border-line/80 bg-black scrollbar-thin">
            <button className="absolute right-3 top-3 p-2 text-2xl text-white/70" onClick={() => setDrawer(false)} aria-label="Close menu"><Ico icon={X} size={22} /></button>
            <Sidebar onNavigate={() => setDrawer(false)} />
          </div>
        </div>
      )}

      <div className="relative lg:flex lg:h-full lg:min-w-0 lg:flex-1 lg:flex-col">
        <LiveBanner />
        <main id="main" className="mx-auto w-full max-w-[1680px] px-4 pb-4 pt-6 sm:px-8 lg:min-h-0 lg:flex-1 lg:overflow-y-auto lg:px-11 lg:pt-7 scrollbar-thin">
          <Outlet />
        </main>
      </div>
    </div>
  );
}
