import { lazy, Suspense, type ReactNode } from 'react';
import { createBrowserRouter, createHashRouter, createRoutesFromElements, Navigate, Outlet, Route, RouterProvider, useLocation } from 'react-router';
import { useAuth } from '@/auth/AuthProvider';
import { EnrollPage, ForgotPasswordPage, LoginPage, NotEduPage, ResetPasswordPage, SignupPage } from '@/auth/AuthPages';
import { AppLayout } from '@/components/Layout';
import { PageLoader } from '@/components/Spinner';
import { ErrorState } from '@/components/EmptyState';
import { Aurora } from '@/components/Aurora';
import { friendlyError } from '@/lib/errors';
import { HomePage } from '@/features/home/HomePage';
import { ClassListPage } from '@/features/classes/ClassListPage';
import { ClassPage } from '@/features/classes/ClassPage';
import { ClassworkPage, ScheduledPage } from '@/features/classes/ClassworkPage';
import { ErrorBoundary } from '@/components/ErrorBoundary';
import { NotFound } from '@/components/NotFound';

const lazyNamed = <T extends Record<string, unknown>>(loader: () => Promise<T>, name: keyof T) =>
  lazy(() => loader().then((m) => ({ default: m[name] as React.ComponentType })));

const JoinActivityPage = lazyNamed(() => import('@/features/activities/JoinActivityPage'), 'JoinActivityPage');
const MakeActivityPage = lazyNamed(() => import('@/features/activities/MakeActivityPage'), 'MakeActivityPage');
const AssignmentPage = lazyNamed(() => import('@/features/activities/AssignmentPage'), 'AssignmentPage');
const SetsPage = lazyNamed(() => import('@/features/sets/SetsPage'), 'SetsPage');
const SetBuilderPage = lazyNamed(() => import('@/features/sets/SetBuilderPage'), 'SetBuilderPage');
const GradesPage = lazyNamed(() => import('@/features/gradebook/GradesPage'), 'GradesPage');
const ShopPage = lazyNamed(() => import('@/features/shop/ShopPage'), 'ShopPage');
const ProfilePage = lazyNamed(() => import('@/features/profile/ProfilePage'), 'ProfilePage');
const MyStuffPage = lazyNamed(() => import('@/features/profile/MyStuffPage'), 'MyStuffPage');
const ChatPage = lazyNamed(() => import('@/features/chat/ChatPage'), 'ChatPage');
const ModerationPage = lazyNamed(() => import('@/features/moderation/ModerationPage'), 'ModerationPage');
const SettingsPage = lazyNamed(() => import('@/features/settings/SettingsPage'), 'SettingsPage');
const HelpPage = lazyNamed(() => import('@/features/settings/HelpPage'), 'HelpPage');
const AdminPage = lazyNamed(() => import('@/features/admin/AdminPage'), 'AdminPage');
const Gallery = lazyNamed(() => import('@/features/avatar/Gallery'), 'Gallery');
const PlayAssignmentPage = lazyNamed(() => import('@/games/play/PlayAssignmentPage'), 'PlayAssignmentPage');
const LivePlayerPage = lazyNamed(() => import('@/games/live/LivePlayerPage'), 'LivePlayerPage');
const LiveHostPage = lazyNamed(() => import('@/games/live/LiveHostPage'), 'LiveHostPage');

function RequireAuth({ children }: { children: ReactNode }) {
  const { session, loading, profile, profileLoading, profileError, signOut, edu } = useAuth();
  const loc = useLocation();
  if (loading || (session && profileLoading)) {
    return (
      <>
        <Aurora />
        <PageLoader label="Loading…" />
      </>
    );
  }
  if (!session) return <Navigate to={`/login?next=${encodeURIComponent(loc.pathname + loc.search)}`} replace />;
  if (!profileError && !edu) return <NotEduPage />;
  if (!profileError && !profile) return <EnrollPage />;
  if (!profile) {
    return (
      <div className="flex min-h-[var(--app-h)] flex-col items-center justify-center gap-4 p-6">
        <Aurora />
        <ErrorState error={friendlyError(profileError) || 'We could not load your account.'} onRetry={() => window.location.reload()} />
        <button className="nav-link" onClick={() => signOut()}>Log out</button>
      </div>
    );
  }
  return <>{children}</>;
}

function TeacherOnly({ children }: { children: ReactNode }) {
  const { isTeacher } = useAuth();
  return isTeacher ? <>{children}</> : <Navigate to="/" replace />;
}

function AdminOnly({ children }: { children: ReactNode }) {
  const { isAdmin } = useAuth();
  return isAdmin ? <>{children}</> : <Navigate to="/" replace />;
}

function StudentOnly({ children }: { children: ReactNode }) {
  const { isTeacher } = useAuth();
  return isTeacher ? <Navigate to="/" replace /> : <>{children}</>;
}

const S = ({ children }: { children: ReactNode }) => (
  <ErrorBoundary>
    <Suspense fallback={<PageLoader />}>{children}</Suspense>
  </ErrorBoundary>
);

// Opened straight from disk (file://) there is no server to map /classes/… back to index.html, so use #/ URLs.
// embedded copies (Cinnabar Games, Quicksilver) live at …/index.html, where path routes can't resolve
const createRouter = window.location.protocol === 'file:' || /\/index\.html$/.test(window.location.pathname) ? createHashRouter : createBrowserRouter;
const router = createRouter(
  createRoutesFromElements(
    <Route element={<Outlet />} errorElement={<RouteError />}>
        {import.meta.env.DEV && <Route path="/__gallery" element={<S><Gallery /></S>} />}
        <Route path="/login" element={<LoginPage />} />
        <Route path="/signup" element={<SignupPage />} />
        <Route path="/forgot-password" element={<ForgotPasswordPage />} />
        <Route path="/reset-password" element={<ResetPasswordPage />} />

        {/* Full-screen game routes (no sidebar) */}
        <Route path="/play/assignment/:assignmentId" element={<RequireAuth><StudentOnly><S><PlayAssignmentPage /></S></StudentOnly></RequireAuth>} />
        <Route path="/play/live/:sessionId" element={<RequireAuth><StudentOnly><S><LivePlayerPage /></S></StudentOnly></RequireAuth>} />
        <Route path="/host/:sessionId" element={<RequireAuth><TeacherOnly><S><LiveHostPage /></S></TeacherOnly></RequireAuth>} />

        <Route element={<RequireAuth><AppLayout /></RequireAuth>}>
          <Route index element={<S><HomePage /></S>} />
          <Route path="join" element={<StudentOnly><S><JoinActivityPage /></S></StudentOnly>} />
          <Route path="make" element={<TeacherOnly><S><MakeActivityPage /></S></TeacherOnly>} />
          <Route path="chat" element={<S><ChatPage /></S>} />
          <Route path="chat/:classId" element={<S><ChatPage /></S>} />
          <Route path="classes" element={<S><ClassListPage /></S>} />
          <Route path="classes/:classId" element={<S><ClassPage /></S>} />
          <Route path="scheduled" element={<S><ScheduledPage /></S>} />
          <Route path="classwork" element={<S><ClassworkPage /></S>} />
          <Route path="assignments/:assignmentId" element={<S><AssignmentPage /></S>} />
          <Route path="grades" element={<S><GradesPage /></S>} />
          <Route path="sets" element={<TeacherOnly><S><SetsPage /></S></TeacherOnly>} />
          <Route path="sets/:setId" element={<TeacherOnly><S><SetBuilderPage /></S></TeacherOnly>} />
          <Route path="shop" element={<StudentOnly><S><ShopPage /></S></StudentOnly>} />
          <Route path="profile" element={<S><ProfilePage /></S>} />
          <Route path="stuff" element={<StudentOnly><S><MyStuffPage /></S></StudentOnly>} />
          <Route path="stuff/:slot" element={<StudentOnly><S><MyStuffPage /></S></StudentOnly>} />
          <Route path="moderation" element={<TeacherOnly><S><ModerationPage /></S></TeacherOnly>} />
          <Route path="admin" element={<AdminOnly><S><AdminPage /></S></AdminOnly>} />
          <Route path="settings" element={<S><SettingsPage /></S>} />
          <Route path="help" element={<S><HelpPage /></S>} />
          <Route path="*" element={<NotFound />} />
        </Route>
          </Route>,
  ),
);

function RouteError() {
  return (
    <div className="flex min-h-[var(--app-h)] flex-col items-center justify-center gap-4 p-6 text-center">
      <Aurora />
      <h1 className="text-3xl font-bold">Something went wrong</h1>
      <button className="btn-primary" onClick={() => window.location.assign('/')}>Go home</button>
    </div>
  );
}

export function App() {
  return <RouterProvider router={router} />;
}
