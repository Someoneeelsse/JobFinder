import { AlertTriangle, Bookmark, CheckCircle2, ExternalLink, EyeOff, Send } from 'lucide-react'
import { Link } from 'react-router'
import { MY_JOB_STATUSES, useJob, type JobFacts, type JobSummary, type Mark, type Match } from '../api'
import { ago, isNew } from '../format'
import { Badge, Kbd, LinkButton, SkillChip, Skeleton, cx, labelText } from '../ui'
import { fieldLabel } from './fields'
import { ContractTag, levelText, remoteText } from './JobCard'
import { EmployerTypePicker } from './EmployerTypePicker'
import { IndustryPicker } from './IndustryPicker'

const ACTIONS: { status: Mark; label: string; done: string; icon: typeof Bookmark; key: string }[] = [
  { status: 'saved', label: 'Save', done: 'Saved', icon: Bookmark, key: 'S' },
  { status: 'applied', label: 'Applied', done: 'Applied', icon: CheckCircle2, key: 'A' },
  { status: 'dismissed', label: 'Dismiss', done: 'Dismissed', icon: EyeOff, key: 'D' },
]

const KIND: Record<string, string> = {
  engineering: 'Hands-on engineering', adjacent: 'Technical, customer-facing', management: 'People management', other: 'Not engineering',
}
const SPECIALTY: Record<string, string> = {
  backend: 'Backend', fullstack: 'Full-stack', frontend: 'Frontend', mobile: 'Mobile', devops: 'DevOps & platform', data: 'Data',
  ml: 'Machine learning', qa: 'QA & testing', security: 'Security', embedded: 'Embedded & hardware', systems: 'Systems & low-level',
  it: 'IT', other: 'General',
}

export function JobDetailPanel({ summary, onMark }: { summary: JobSummary; onMark: (job: JobSummary, status: Mark) => void }) {
  const detail = useJob(summary.id)
  const job = summary
  const facts = detail.data?.facts ?? null
  const brief = job.brief ?? detail.data?.brief ?? null

  return (
    <article key={job.id} className="mx-auto flex max-w-[880px] animate-fade-in flex-col gap-8 px-5 py-8 sm:px-10 sm:py-10">
      <header className="flex flex-col gap-4">
        <div className="eyebrow flex flex-wrap items-center gap-x-2 text-accent">
          {job.company}
          {job.via && <span className="tracking-normal text-faint normal-case">via {job.via}</span>}
        </div>
        <h1 className="font-display text-3xl leading-[1.05] font-bold tracking-[-0.025em] sm:text-[40px]">{job.title}</h1>
        <div className="flex flex-wrap items-center gap-x-5 gap-y-1.5 text-sm text-muted">
          {job.location && <span>{job.location}</span>}
          <span>Posted {ago(job.posted_at ?? job.first_seen_at)}</span>
          {job.employment_type && <span>{job.employment_type}</span>}
          {job.department && <span>{job.department}</span>}
          {job.salary && <span className="font-semibold text-ok">{job.salary}</span>}
        </div>
        <div className="flex flex-wrap gap-1.5">
          {isNew(job.first_seen_at) && <Badge tone="accent">New</Badge>}
          <EmployerTypePicker
            type={detail.data?.employer ? detail.data.employer.type : job.employer_type}
            decidedBy={detail.data?.employer?.decided_by ?? null}
            employerId={detail.data?.employer?.id ?? job.employer_id}
          />
          {job.contract && <ContractTag contract={job.contract} />}
          <IndustryPicker
            industry={job.industry}
            employerIndustry={detail.data?.employer?.industry ?? null}
            decidedBy={detail.data?.employer?.industry_by ?? null}
            employerId={detail.data?.employer?.id ?? job.employer_id}
          />
          {job.field !== 'other' && <Badge>{fieldLabel(job.field)}</Badge>}
        </div>
      </header>

      <div className="flex flex-wrap items-center gap-2">
        {job.apply_url && (
          <LinkButton href={job.apply_url} variant="primary" icon={<Send className="size-4" />}>
            Apply
          </LinkButton>
        )}
        <LinkButton href={job.url} variant={job.apply_url ? 'secondary' : 'primary'} icon={<ExternalLink className="size-4" />}>
          View posting
        </LinkButton>
        <div className="flex gap-1.5 sm:ml-auto">
          {job.mark && ['interview', 'offer', 'rejected'].includes(job.mark) && (
            <Link to="/my-jobs" className="inline-flex h-10 items-center rounded-sm bg-accent px-3.5 text-sm font-semibold text-white">
              {MY_JOB_STATUSES.find((s) => s.value === job.mark)?.label}
            </Link>
          )}
          {ACTIONS.map(({ status, label, done, icon: Icon, key }) => {
            const on = job.mark === status
            return (
              <button
                key={status}
                type="button"
                onClick={() => onMark(job, status)}
                title={`${on ? 'Undo' : label} (${key})`}
                aria-pressed={on}
                className={cx(
                  'inline-flex h-10 items-center gap-2 rounded-sm px-3.5 text-sm font-semibold transition-colors',
                  on ? 'bg-ink text-paper' : 'border border-line-strong bg-surface text-muted hover:border-ink hover:text-ink',
                )}
              >
                <Icon className="size-4" />
                {on ? done : label}
              </button>
            )
          })}
        </div>
      </div>

      {(detail.data?.also ?? job.also) && <AlsoPosted also={(detail.data?.also ?? job.also)!} />}

      <FitSection job={job} facts={facts} brief={brief} loading={detail.isPending} />

      <section>
        <h2 className="mb-4 border-b border-ink pb-2 text-xl font-bold">About the job</h2>
        {detail.isPending ? (
          <div className="space-y-2.5">
            {[100, 96, 92, 98, 70, 94, 88, 60].map((width, i) => (
              <div key={i} style={{ width: `${width}%` }}>
                <Skeleton className="h-3.5" />
              </div>
            ))}
          </div>
        ) : detail.data?.description ? (
          <div className="max-w-[68ch] text-[15px] leading-[1.75] whitespace-pre-line text-text">{detail.data.description}</div>
        ) : (
          <p className="text-sm text-muted">No description stored for this job. Open the posting to read it.</p>
        )}
      </section>

      <footer className="flex flex-wrap items-center gap-x-5 gap-y-2 border-t border-line pt-4 text-xs text-faint">
        {[[['J', 'K'], 'move'], [['S'], 'save'], [['A'], 'applied'], [['D'], 'dismiss'], [['O'], 'open posting']].map(([keys, label]) => (
          <span key={label as string} className="flex items-center gap-1">
            {(keys as string[]).map((k) => (
              <Kbd key={k}>{k}</Kbd>
            ))}
            {label as string}
          </span>
        ))}
      </footer>
    </article>
  )
}

function FitSection({ job, facts, brief, loading }: { job: JobSummary; facts: JobFacts | null; brief: JobSummary['brief']; loading: boolean }) {
  const match = job.match
  const have = brief?.skills.filter((s) => s.have) ?? []
  const missing = brief?.skills.filter((s) => !s.have) ?? []
  const rows: [string, string | null][] = facts || brief
    ? [
        ['Kind of work', facts ? `${KIND[facts.work_kind] ?? facts.work_kind} · ${SPECIALTY[facts.specialty] ?? facts.specialty}` : null],
        ['Level', levelText(brief)],
        ['Work mode', remoteText(brief, job.is_remote)],
        ['Where you can work from', facts?.allowed_regions.length ? facts.allowed_regions.join(', ') : 'Not limited in the posting'],
        ['Languages', facts?.required_languages.length ? facts.required_languages.join(', ') : 'None stated'],
      ]
    : []

  return (
    <section className="border border-ink bg-surface">
      <div className="flex flex-col gap-5 p-5 sm:p-6">
        <div className="flex min-w-0 flex-1 flex-col gap-2">
          <div className="flex flex-wrap items-baseline justify-between gap-x-4 gap-y-1">
            <h2 className={cx('text-3xl font-bold', match?.label === 'strong_apply' && 'text-accent')}>
              {match && !match.stale && match.label ? labelText[match.label] : match ? 'Outdated match' : 'Not matched yet'}
            </h2>
            {match && <span className="tabular text-sm text-faint">Match {match.score}/100</span>}
          </div>
          {match ? (
            <>
              {(facts?.summary || brief?.summary) && <p className="text-[15px] leading-relaxed text-text">{facts?.summary || brief?.summary}</p>}
              {match.stale && (
                <p className="text-sm text-warn">
                  Outdated: made for an older profile or by an older method. <Link to="/profile" className="font-semibold underline">Read again</Link> for an up-to-date score.
                </p>
              )}
              {match.concerns && (
                <p className="mt-1 flex gap-2 bg-warn-soft px-3 py-2 text-[13px] leading-relaxed text-warn">
                  <AlertTriangle className="mt-0.5 size-4 shrink-0" />
                  {match.concerns}
                </p>
              )}
            </>
          ) : (
            <p className="text-sm text-muted">
              The AI hasn't read this job yet. <Link to="/profile" className="font-semibold text-accent hover:underline">Read jobs</Link> from your profile, or press Score on a filtered list.
            </p>
          )}
        </div>
      </div>

      {match?.review && <ReviewBlock match={match} />}

      {(have.length > 0 || missing.length > 0) && (
        <div className="grid gap-px border-t border-line bg-line sm:grid-cols-2">
          <div className="bg-surface p-5 sm:p-6">
            <div className="eyebrow mb-3">You have · {have.length}</div>
            <div className="flex flex-wrap gap-1.5">{have.length ? have.map((s) => <SkillChip key={s.name} name={s.name} have size="md" />) : <span className="text-sm text-faint">None of the must-haves</span>}</div>
          </div>
          <div className="bg-surface p-5 sm:p-6">
            <div className="eyebrow mb-3">You're missing · {missing.length}</div>
            <div className="flex flex-wrap gap-1.5">{missing.length ? missing.map((s) => <SkillChip key={s.name} name={s.name} have={false} size="md" />) : <span className="text-sm text-ok">Nothing: you cover every must-have</span>}</div>
          </div>
        </div>
      )}

      {rows.length > 0 && (
        <dl className="grid border-t border-line sm:grid-cols-2">
          {rows
            .filter(([, value]) => value)
            .map(([label, value]) => (
              <div key={label} className="flex flex-col gap-0.5 border-b border-line px-5 py-3 last:border-b-0 sm:px-6 sm:odd:border-r">
                <dt className="eyebrow">{label}</dt>
                <dd className="text-sm text-ink">{value}</dd>
              </div>
            ))}
        </dl>
      )}

      {facts && facts.nice_to_have_skills.length > 0 && (
        <div className="border-t border-line px-5 py-4 sm:px-6">
          <div className="eyebrow mb-2">Nice to have</div>
          <div className="flex flex-wrap gap-1.5">
            {facts.nice_to_have_skills.map((s) => (
              <Badge key={s} tone="outline">
                {s}
              </Badge>
            ))}
          </div>
        </div>
      )}
      {loading && !facts && <Skeleton className="m-5 h-16" />}
    </section>
  )
}

function ReviewBlock({ match }: { match: Match }) {
  const review = match.review!
  const changed = review.adjustment !== 0
  return (
    <div className="border-t border-line bg-paper px-5 py-5 sm:px-6">
      <div className="mb-3 flex flex-wrap items-center justify-between gap-3">
        <span className="eyebrow">Second opinion with your CV</span>
        <span className="text-xs text-faint">{review.model}</span>
      </div>
      {changed && (
        <p className="mb-3 flex flex-wrap items-center gap-2 text-sm">
          <span className="tabular font-display font-bold text-muted line-through decoration-1">{match.base_score}</span>
          <span className="text-faint">→</span>
          <span className={cx('tabular font-display text-lg font-bold', review.adjustment > 0 ? 'text-ok' : 'text-danger')}>{match.score}</span>
          <span className="text-text">{review.reason}</span>
        </p>
      )}
      {review.why && <p className="text-[15px] leading-relaxed text-text">{review.why}</p>}
      {review.stress && (
        <p className="mt-3 border-l-[3px] border-accent pl-3 text-sm leading-relaxed text-ink">
          <span className="font-semibold">What to stress: </span>
          {review.stress}
        </p>
      )}
    </div>
  )
}

function AlsoPosted({ also }: { also: NonNullable<JobSummary['also']> }) {
  return (
    <details className="group border border-line bg-paper px-5 py-3 text-sm">
      <summary className="cursor-pointer font-semibold text-ink">
        Also posted {also.count} more {also.count === 1 ? 'time' : 'times'}
        <span className="font-normal text-muted"> · {also.sources.join(', ')}</span>
      </summary>
      <ul className="mt-2 flex flex-col gap-1">
        {also.postings.map((p) => (
          <li key={p.id}>
            <a href={p.url} target="_blank" rel="noreferrer" className="text-muted hover:text-accent hover:underline">
              {p.location || 'Location not given'} · {p.source}
            </a>
          </li>
        ))}
      </ul>
    </details>
  )
}
