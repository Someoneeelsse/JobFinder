import { type ReactNode } from 'react'
import { BrowserRouter, NavLink, Route, Routes } from 'react-router'
import { QueryClient, QueryClientProvider } from '@tanstack/react-query'
import { useOverview, type Task } from './api'
import { number } from './format'
import { ProgressBar, ToastProvider, cx } from './ui'
import { HomePage } from './pages/HomePage'
import { JobsPage } from './pages/JobsPage'
import { MyJobsPage } from './pages/MyJobsPage'
import { ProfilePage } from './pages/ProfilePage'
import { CompaniesPage } from './pages/CompaniesPage'
import { TaskWatcher } from './components/tasks'

const queryClient = new QueryClient({
  defaultOptions: { queries: { retry: 1, refetchOnWindowFocus: false, staleTime: 15_000 } },
})

export default function App() {
  return (
    <QueryClientProvider client={queryClient}>
      <ToastProvider>
        <TaskWatcher />
        <BrowserRouter>
          <div className="flex h-full flex-col">
            <TopBar />
            <main className="min-h-0 flex-1">
              <Routes>
                <Route path="/" element={<HomePage />} />
                <Route path="/jobs" element={<JobsPage />} />
                <Route path="/my-jobs" element={<MyJobsPage />} />
                <Route path="/shortlist" element={<MyJobsPage />} />
                <Route path="/profile" element={<ProfilePage />} />
                <Route path="/admin" element={<CompaniesPage />} />
                <Route path="/companies" element={<CompaniesPage />} />
                <Route path="*" element={<HomePage />} />
              </Routes>
            </main>
          </div>
        </BrowserRouter>
      </ToastProvider>
    </QueryClientProvider>
  )
}

export function Logo({ className = 'size-7' }: { className?: string }) {
  return (
    <svg viewBox="0 0 32 32" className={className} aria-hidden>
      <rect width="32" height="32" rx="2" fill="#121211" />
      <rect x="7" y="7" width="11" height="11" fill="#f6f4ef" />
      <rect x="16" y="16" width="9" height="9" fill="#2b2bd9" />
    </svg>
  )
}

function TopBar() {
  const overview = useOverview().data
  const shortlist = overview ? overview.marks.saved + overview.marks.applied + (overview.marks.interview ?? 0) + (overview.marks.offer ?? 0) : 0
  const running = overview && (overview.tasks.fetch ?? overview.tasks.score ?? overview.tasks.review ?? overview.tasks.extract ?? overview.tasks.industries)
  return (
    <header className="relative z-20 shrink-0 border-b border-line bg-paper">
      <div className="flex h-16 items-center gap-6 px-4 sm:px-6">
        <NavLink to="/" className="flex shrink-0 items-center gap-2.5" aria-label="JobFinder home">
          <Logo />
          <span className="font-display text-[19px] font-extrabold tracking-tight text-ink">JobFinder</span>
        </NavLink>
        <nav aria-label="Main" className="hidden h-full items-stretch gap-1 md:flex">
          <Links shortlist={shortlist} strong={overview?.strong_matches ?? 0} />
        </nav>
        <div className="ml-auto flex items-center gap-4">
          {overview?.tasks.score && <Activity task={overview.tasks.score} verb="Reading" unit="jobs" />}
          {overview?.tasks.review && <Activity task={overview.tasks.review} verb="Reviewing" unit="matches" />}
          {overview?.tasks.industries && <Activity task={overview.tasks.industries} verb="Sorting" unit="companies" />}
          {overview?.tasks.fetch && <Activity task={overview.tasks.fetch} verb="Fetching" unit="companies" />}
          <NavLink to="/admin" className={({ isActive }) => cx('text-xs font-medium', isActive ? 'text-ink' : 'text-faint hover:text-ink')}>
            Admin
          </NavLink>
        </div>
      </div>
      <nav aria-label="Main" className="flex h-11 items-stretch gap-1 overflow-x-auto border-t border-line px-2 [scrollbar-width:none] md:hidden">
        <Links shortlist={shortlist} strong={overview?.strong_matches ?? 0} />
      </nav>
      {running && <ProgressBar className="absolute inset-x-0 -bottom-px h-0.5" done={running.done} total={running.total} />}
    </header>
  )
}

function Links({ shortlist, strong }: { shortlist: number; strong: number }) {
  return (
    <>
      <TopLink to="/" end>
        For you
      </TopLink>
      <TopLink to="/jobs" count={strong || undefined} accent>
        Jobs
      </TopLink>
      <TopLink to="/my-jobs" count={shortlist || undefined}>
        My jobs
      </TopLink>
      <TopLink to="/profile">Profile</TopLink>
    </>
  )
}

function TopLink({ to, end, count, accent, children }: { to: string; end?: boolean; count?: number; accent?: boolean; children: ReactNode }) {
  return (
    <NavLink
      to={to}
      end={end}
      className={({ isActive }) =>
        cx(
          'relative inline-flex shrink-0 items-center gap-2 px-3 text-sm font-medium transition-colors',
          isActive ? 'text-ink after:absolute after:inset-x-3 after:bottom-0 after:h-[3px] after:bg-accent' : 'text-muted hover:text-ink',
        )
      }
    >
      {children}
      {count !== undefined && (
        <span className={cx('tabular inline-flex h-5 min-w-5 items-center justify-center rounded-sm px-1.5 text-[11px] font-semibold', accent ? 'bg-accent text-white' : 'bg-sunk text-muted')}>
          {number(count)}
        </span>
      )}
    </NavLink>
  )
}

function Activity({ task, verb, unit }: { task: Task; verb: string; unit: string }) {
  return (
    <div className="hidden max-w-72 items-center gap-2.5 text-[13px] lg:flex" title={task.label}>
      <span className="size-2 shrink-0 animate-pulse bg-accent" />
      <span className="tabular font-semibold text-ink">
        {verb} {task.total ? `${number(task.done)}/${number(task.total)} ${unit}` : '…'}
      </span>
      <span className="truncate text-muted">{task.label}</span>
    </div>
  )
}
