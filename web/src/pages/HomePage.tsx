import { useMemo, useState } from 'react'
import { Link, useNavigate } from 'react-router'
import { ArrowRight, ArrowUpRight, FileUp, Search, Sparkles, Target } from 'lucide-react'
import { EMPLOYER_GROUPS, useJobs, useMyJobs, useOverview, useProfile, useScoring, type JobFilters } from '../api'
import { number, plural } from '../format'
import { JobCard } from '../components/JobCard'
import { Segmented, Skeleton, Stat, cx } from '../ui'

const BEST_NEW: JobFilters = { text: '', countries: [], fields: [], companies: [], remote: false, pays: false, posted: 14, minScore: 70, status: 'all', sort: 'match', employers: [], contracts: [], industries: [] }

function greeting(): string {
  const hour = new Date().getHours()
  return hour < 5 ? 'Up late.' : hour < 12 ? 'Good morning.' : hour < 18 ? 'Good afternoon.' : 'Good evening.'
}

export function HomePage() {
  const overview = useOverview().data
  const scoring = useScoring().data
  const hasProfile = overview?.scoring.has_profile ?? false
  const today = new Date().toLocaleDateString('en-GB', { weekday: 'long', day: 'numeric', month: 'long' })

  return (
    <div className="h-full overflow-y-auto">
      <div className="mx-auto max-w-6xl px-4 pt-10 pb-24 sm:px-8 sm:pt-14">
        <header className="animate-rise">
          <div className="eyebrow mb-4">{today}</div>
          <h1 className="font-display text-5xl leading-[0.95] font-extrabold tracking-[-0.035em] sm:text-7xl">{greeting()}</h1>
          <p className="mt-5 max-w-2xl font-display text-xl leading-snug font-medium tracking-tight text-muted sm:text-2xl">
            {!overview ? (
              <Skeleton className="h-7 w-80" />
            ) : !hasProfile ? (
              <>Add your CV and JobFinder rates every job you follow against it, so the right ones find you.</>
            ) : overview.strong_matches ? (
              <>
                <span className="text-ink">{plural(overview.strong_matches, 'strong match', 'strong matches')}</span> waiting for you, out of {number(overview.open_jobs)} open jobs at {number(overview.hiring_companies)} companies.
              </>
            ) : (
              <>{number(overview.open_jobs)} open jobs at {number(overview.hiring_companies)} companies. No strong matches yet: new ones show up here.</>
            )}
          </p>
        </header>

        {overview && (
          <div className="mt-10 grid animate-rise grid-cols-2 gap-y-6 border-y border-line py-6 sm:grid-cols-4" style={{ animationDelay: '60ms' }}>
            <Stat label="Strong matches" value={number(overview.strong_matches)} sub={`scored ${overview.strong_threshold}+`} accent />
            <Stat label="Saved" value={number(overview.marks.saved)} />
            <Stat label="Applied" value={number(overview.marks.applied)} />
            <Stat label="Interviews" value={number(overview.marks.interview ?? 0)} />
          </div>
        )}

        {overview && !hasProfile && <Onboarding />}

        {hasProfile && (
          <div className="mt-12 grid gap-12 lg:grid-cols-[1fr_320px]">
            <BestNew />
            <aside className="flex flex-col gap-10">
              <MyJobsPreview />
              {scoring?.search && <SearchSummary countries={scoring.search.countries} fields={scoring.search.fields} />}
            </aside>
          </div>
        )}
      </div>
    </div>
  )
}

function Onboarding() {
  const steps = [
    { icon: <FileUp className="size-5" />, title: 'Add your CV', text: 'Drop a PDF. The AI fills in your profile; you check it.' },
    { icon: <Target className="size-5" />, title: 'Say what you want', text: 'Countries, fields of work, roles. Only those jobs are read.' },
    { icon: <Sparkles className="size-5" />, title: 'Let the AI read', text: 'Each job once. Every match shows the skills you have and miss.' },
  ]
  return (
    <section className="mt-12 grid animate-rise gap-px border border-ink bg-ink sm:grid-cols-3" style={{ animationDelay: '120ms' }}>
      {steps.map((step, i) => (
        <div key={step.title} className="flex flex-col gap-3 bg-paper p-6">
          <div className="flex items-center justify-between">
            <span className="font-display text-4xl font-extrabold text-line-strong">0{i + 1}</span>
            <span className="text-accent">{step.icon}</span>
          </div>
          <h2 className="text-xl font-bold">{step.title}</h2>
          <p className="text-sm text-muted">{step.text}</p>
        </div>
      ))}
      <Link to="/profile" className="group flex items-center justify-between bg-ink px-6 py-4 text-paper sm:col-span-3">
        <span className="font-display text-lg font-semibold">Set up your profile</span>
        <ArrowRight className="size-5 transition-transform group-hover:translate-x-1" />
      </Link>
    </section>
  )
}

type Who = 'all' | 'direct' | 'consultancy'
const WHO_KEY = 'jobfinder.forYou.who'

function savedWho(): Who {
  try {
    const value = localStorage.getItem(WHO_KEY)
    return value === 'direct' || value === 'consultancy' ? value : 'all'
  } catch {
    return 'all'
  }
}

function BestNew() {
  const [who, setWho] = useState<Who>(savedWho)
  const choose = (value: Who) => {
    setWho(value)
    try {
      localStorage.setItem(WHO_KEY, value)
    } catch {
    }
  }
  const employers = EMPLOYER_GROUPS.find((g) => g.key === who)?.types ?? []
  const filters = useMemo(() => ({ ...BEST_NEW, employers }), [who])
  const query = `min=70&posted=14${employers.length ? `&employers=${employers.join(',')}` : ''}`
  const jobs = useJobs(filters)
  const navigate = useNavigate()
  const items = useMemo(() => jobs.data?.pages[0]?.items.slice(0, 8) ?? [], [jobs.data])
  const total = jobs.data?.pages[0]?.total ?? 0
  return (
    <section className="min-w-0 animate-rise" style={{ animationDelay: '160ms' }}>
      <div className="mb-4 flex items-end justify-between gap-4 border-b border-ink pb-3">
        <div>
          <h2 className="text-3xl font-bold">Best new matches</h2>
          <p className="mt-1 text-sm text-muted">Scored 70+ and posted in the last two weeks.</p>
        </div>
        <Link to={`/jobs?${query}`} className="group inline-flex shrink-0 items-center gap-1.5 text-sm font-semibold text-ink hover:text-accent">
          All {total ? number(total) : ''} <ArrowRight className="size-4 transition-transform group-hover:translate-x-0.5" />
        </Link>
      </div>
      <Segmented
        size="sm"
        className="mb-3 w-full sm:w-80"
        options={[{ value: 'all', label: 'All' }, { value: 'direct', label: 'Direct' }, { value: 'consultancy', label: 'Consultancy' }]}
        value={who}
        onChange={choose}
      />
      {jobs.isPending ? (
        <div className="flex flex-col gap-3">
          {Array.from({ length: 4 }, (_, i) => (
            <Skeleton key={i} className="h-24" />
          ))}
        </div>
      ) : items.length === 0 ? (
        <div className="border border-dashed border-line-strong px-6 py-12 text-center">
          <div className="font-display text-lg font-semibold text-ink">Nothing new above 70 yet</div>
          <p className="mt-1 text-sm text-muted">
            Fetch jobs or let the AI read more of them. <Link to="/jobs" className="font-semibold text-accent hover:underline">Browse all jobs</Link>
          </p>
        </div>
      ) : (
        <ul className="divide-y divide-line">
          {items.map((job, i) => (
            <li key={job.id} className="animate-rise" style={{ animationDelay: `${200 + i * 40}ms` }}>
              <JobCard job={job} rank={i + 1} className="px-0 hover:bg-transparent sm:px-0" onSelect={() => navigate(`/jobs?${query}&job=${job.id}`)} />
            </li>
          ))}
        </ul>
      )}
    </section>
  )
}

function MyJobsPreview() {
  const items = useMyJobs().data?.items.slice(0, 5) ?? []
  return (
    <section>
      <div className="mb-3 flex items-end justify-between border-b border-ink pb-2">
        <h2 className="text-xl font-bold">My jobs</h2>
        <Link to="/my-jobs" className="text-sm font-semibold text-ink hover:text-accent">
          Open
        </Link>
      </div>
      {items.length === 0 ? (
        <p className="py-3 text-sm text-muted">Save jobs you like (S) to keep them here.</p>
      ) : (
        <ul className="divide-y divide-line">
          {items.map((job) => (
            <li key={job.id}>
              <Link to={`/jobs?job=${job.id}`} className="group flex items-center gap-3 py-3">
                <span className="min-w-0 flex-1">
                  <span className="block truncate text-sm font-semibold text-ink group-hover:text-accent">{job.title}</span>
                  <span className="block truncate text-xs text-muted capitalize">
                    {job.mark} · {job.company}
                  </span>
                </span>
                <ArrowUpRight className="size-4 shrink-0 text-faint group-hover:text-accent" />
              </Link>
            </li>
          ))}
        </ul>
      )}
    </section>
  )
}

function SearchSummary({ countries, fields }: { countries: string[]; fields: string[] }) {
  const options = useProfile().data?.options
  const countryNames = new Map(options?.countries.map((c) => [c.code, `${c.flag} ${c.label}`]) ?? [])
  return (
    <section>
      <div className="mb-3 flex items-end justify-between border-b border-ink pb-2">
        <h2 className="text-xl font-bold">Your search</h2>
        <Link to="/profile?section=wants" className="text-sm font-semibold text-ink hover:text-accent">
          Edit
        </Link>
      </div>
      <dl className="flex flex-col gap-3 text-sm">
        <div>
          <dt className="eyebrow mb-1">Countries</dt>
          <dd className="text-ink">{countries.length ? countries.map((c) => countryNames.get(c) ?? c).join(', ') : 'Anywhere'}</dd>
        </div>
        <div>
          <dt className="eyebrow mb-1">Fields of work</dt>
          <dd className="flex flex-wrap gap-1.5">
            {fields.length ? fields.map((f) => <span key={f} className={cx('rounded-sm bg-sunk px-2 py-0.5 text-[13px] text-ink')}>{options?.fields[f] ?? f}</span>) : 'All fields'}
          </dd>
        </div>
      </dl>
      <Link to="/jobs" className="mt-5 inline-flex items-center gap-2 text-sm font-semibold text-accent hover:underline">
        <Search className="size-4" /> Search all jobs
      </Link>
    </section>
  )
}
