import { useMemo } from 'react'
import { useNavigate } from 'react-router'
import { Bookmark, ExternalLink, X } from 'lucide-react'
import { MY_JOB_STATUSES, useMarkJob, useMyJobs, type JobSummary, type Mark } from '../api'
import { number } from '../format'
import { JobCard } from '../components/JobCard'
import { Empty, IconButton, PageHeader, Select, Skeleton, useToast } from '../ui'

const ORDER: Exclude<Mark, 'dismissed'>[] = ['offer', 'interview', 'applied', 'saved', 'rejected']

export function MyJobsPage() {
  const mine = useMyJobs()
  const items = mine.data?.items ?? []
  const groups = useMemo(() => ORDER.map((status) => ({ status, jobs: items.filter((j) => j.mark === status) })).filter((g) => g.jobs.length), [items])
  const label = (status: Mark) => MY_JOB_STATUSES.find((s) => s.value === status)?.label ?? status

  return (
    <div className="h-full overflow-y-auto">
      <div className="mx-auto max-w-4xl px-4 pt-10 pb-24 sm:px-8">
        <PageHeader eyebrow="Your applications" title="My jobs">
          {items.length ? groups.map((g) => `${number(g.jobs.length)} ${label(g.status).toLowerCase()}`).join(' · ') : null}
        </PageHeader>
        {mine.isPending ? (
          <div className="space-y-3">
            <Skeleton className="h-24" />
            <Skeleton className="h-24" />
          </div>
        ) : !items.length ? (
          <Empty icon={<Bookmark className="size-5" />} title="Nothing here yet">
            Save a job on the Jobs page (or press S) and it shows up here. Then move it along: applied, interview, offer.
          </Empty>
        ) : (
          <div className="flex flex-col gap-10">
            {groups.map((group) => (
              <section key={group.status}>
                <header className="mb-1 flex items-baseline justify-between border-b border-ink pb-2">
                  <h2 className="text-2xl font-bold">{label(group.status)}</h2>
                  <span className="tabular font-display text-xl font-bold text-faint">{number(group.jobs.length)}</span>
                </header>
                <ul className="divide-y divide-line">
                  {group.jobs.map((job) => (
                    <Row key={job.id} job={job} />
                  ))}
                </ul>
              </section>
            ))}
          </div>
        )}
      </div>
    </div>
  )
}

function Row({ job }: { job: JobSummary }) {
  const mark = useMarkJob()
  const toast = useToast()
  const navigate = useNavigate()
  const status = job.mark as Exclude<Mark, 'dismissed'>
  const move = (next: Mark | null) =>
    mark.mutate(
      { id: job.id, status: next },
      {
        onSuccess: () =>
          next
            ? toast(`Moved to ${MY_JOB_STATUSES.find((s) => s.value === next)?.label}`, { tone: 'ok' })
            : toast('Removed from My jobs', { action: { label: 'Undo', run: () => mark.mutate({ id: job.id, status }) } }),
        onError: (e) => toast(e.message, { tone: 'danger' }),
      },
    )
  return (
    <li className="flex items-start gap-2">
      <JobCard job={{ ...job, mark: null }} className="px-0 hover:bg-transparent sm:px-0" onSelect={() => navigate(`/jobs?job=${job.id}`)} />
      <div className="flex shrink-0 items-center gap-1 py-4">
        <Select aria-label="Status" value={status} onChange={(e) => move(e.target.value as Mark)} className="h-9 w-32 text-[13px]">
          {MY_JOB_STATUSES.map((s) => (
            <option key={s.value} value={s.value}>
              {s.label}
            </option>
          ))}
        </Select>
        <a href={job.apply_url ?? job.url} target="_blank" rel="noreferrer" title="Open the posting" className="inline-flex size-9 items-center justify-center rounded-sm text-muted hover:bg-hover hover:text-ink">
          <ExternalLink className="size-4" />
        </a>
        <IconButton label="Remove from My jobs" onClick={() => move(null)}>
          <X className="size-4" />
        </IconButton>
      </div>
    </li>
  )
}
