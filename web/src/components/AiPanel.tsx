import { Link } from 'react-router'
import { AlertTriangle, Play, Square } from 'lucide-react'
import { useIndustries, useOverview, useProfile, useScoring, useStartIndustries, useStopTask, type MarkAgreement, type ProfileResponse, type ReadWho } from '../api'
import { duration, number } from '../format'
import { useScoringRun } from './scoring'
import { ReviewPanel } from './ReviewPanel'
import { Button, ProgressBar, Segmented, Skeleton, cx } from '../ui'
import { useState, type ReactNode } from 'react'

export function AiPanel() {
  const options = useProfile().data?.options
  if (!options) return <Skeleton className="h-60" />
  return (
    <div className="flex flex-col gap-6">
      <ReaderCard dirty={false} options={options} />
      <IndustryCard />
    </div>
  )
}

function IndustryCard() {
  const status = useIndustries().data
  const start = useStartIndustries()
  const stop = useStopTask()
  const busy = useOverview().data?.tasks
  const task = status?.task?.state === 'running' ? status.task : null
  const otherRun = !task && !!(busy?.score || busy?.review)
  return (
    <Panel title="Industries">
      {!status ? (
        <Skeleton className="h-24" />
      ) : (
        <div className="flex flex-col gap-5">
          <div className="grid grid-cols-2 gap-y-4 sm:grid-cols-4">
            <Mini label="Waiting" value={number(status.pending)} highlight={status.pending > 0} />
            <Mini label="Read by the AI" value={number(status.ai)} />
            <Mini label="Consultancies" value={number(status.type)} />
            <Mini label="From lists / you" value={number(status.list + status.you)} />
          </div>
          {task ? (
            <div className="flex flex-col gap-2">
              <div className="flex items-center justify-between text-sm">
                <span className="tabular font-semibold text-ink">
                  {number(task.done)} / {number(task.total)}
                </span>
                <Button size="sm" variant="ghost" icon={<Square className="size-3" />} onClick={() => stop.mutate(task.id)} disabled={stop.isPending}>
                  Stop
                </Button>
              </div>
              <ProgressBar done={task.done} total={task.total} />
              <span className="truncate text-xs text-faint">{task.label}</span>
            </div>
          ) : (
            <div className="flex flex-wrap items-center justify-between gap-3 border-t border-line pt-4">
              <span className="text-[13px] text-muted">
                {status.pending
                  ? otherRun
                    ? 'The AI is busy reading jobs: start this when it finishes.'
                    : 'The AI reads one posting per company and picks its industry. Companies with the most jobs go first.'
                  : 'Every company has an industry. New ones are read after the next fetch (or by the daily run).'}
              </span>
              <Button size="sm" variant="primary" icon={<Play className="size-3.5" />} disabled={!status.pending || otherRun} loading={start.isPending} onClick={() => start.mutate(null)}>
                Read {status.pending ? number(status.pending) : ''}
              </Button>
            </div>
          )}
        </div>
      )}
    </Panel>
  )
}

function Panel({ title, actions, children, className }: { title: ReactNode; actions?: ReactNode; children: ReactNode; className?: string }) {
  return (
    <section className={cx('flex flex-col border border-line bg-surface', className)}>
      <header className="flex items-center justify-between gap-3 border-b border-line px-5 py-4">
        <h2 className="text-xl font-bold">{title}</h2>
        {actions}
      </header>
      <div className="flex flex-1 flex-col p-5">{children}</div>
    </section>
  )
}



function ReaderCard({ dirty, options }: { dirty: boolean; options: ProfileResponse['options'] }) {
  const scoring = useScoring()
  const stop = useStopTask()
  const { run: start, running, starting } = useScoringRun()
  const s = scoring.data
  const task = running ?? (s?.task?.state === 'running' ? s.task : null)
  const [who, setWho] = useState<ReadWho>('all')
  const run = (limit: number | null) => start({ limit, who })
  const waiting = s ? (who === 'all' ? s.pending : (s.pending_by_employer?.[who] ?? s.pending)) : 0
  const countryNames = new Map(options.countries.map((c) => [c.code, `${c.flag} ${c.label}`]))

  return (
    <Panel title="The AI reader" actions={s && <span className="text-xs text-faint">{s.model} · on your PC</span>}>
      {!s ? (
        <Skeleton className="h-36" />
      ) : !s.has_profile ? (
        <p className="text-sm leading-relaxed text-muted">Save your profile first. Then the AI reads every job in your countries and fields of work once, and each one gets a score showing the skills you have and miss.</p>
      ) : (
        <div className="flex flex-col gap-5">
          {s.problem && (
            <p className="flex gap-2 bg-warn-soft px-3 py-2 text-sm text-warn">
              <AlertTriangle className="mt-0.5 size-4 shrink-0" />
              {s.problem}
            </p>
          )}
          <div className="grid grid-cols-2 gap-y-4 sm:grid-cols-4">
            <Mini label="In your search" value={number(s.candidates)} />
            <Mini label="Waiting" value={number(s.pending)} highlight={s.pending > 0} />
            <Mini label="Read" value={number(s.scored)} />
            <Mini label="Strong" value={number(s.strong)} />
          </div>
          {s.search && (
            <p className="text-[13px] leading-relaxed text-muted">
              <span className="font-semibold text-ink">Searching </span>
              {s.search.countries.length ? s.search.countries.map((c) => countryNames.get(c) ?? c).join(', ') : 'any country'}
              {' · '}
              {s.search.fields.length ? s.search.fields.map((f) => options.fields[f] ?? f).join(', ') : 'all fields of work'}
            </p>
          )}
          {s.pending_by_employer && s.pending > 0 && !task && (
            <div className="flex flex-col gap-1.5">
              <span className="eyebrow">Read jobs at</span>
              <Segmented
                className="w-full sm:w-[28rem]"
                options={[
                  { value: 'all', label: `All · ${number(s.pending)}` },
                  { value: 'direct', label: `Direct · ${number(s.pending_by_employer.direct)}` },
                  { value: 'consultancy', label: `Consultancy · ${number(s.pending_by_employer.consultancy)}` },
                ]}
                value={who}
                onChange={setWho}
              />
            </div>
          )}
          {task ? (
            <div className="flex flex-col gap-2">
              <div className="flex items-center justify-between text-sm">
                <span className="tabular font-semibold text-ink">
                  {number(task.done)} / {number(task.total)}
                  <span className="ml-2 font-normal text-muted">about {duration(task.done ? (task.elapsed / task.done) * (task.total - task.done) : s.estimate_seconds)} left</span>
                </span>
                <Button size="sm" variant="ghost" icon={<Square className="size-3" />} onClick={() => stop.mutate(task.id)} disabled={stop.isPending}>
                  Stop
                </Button>
              </div>
              <ProgressBar done={task.done} total={task.total} />
              <span className="truncate text-xs text-faint">{task.label}</span>
            </div>
          ) : (
            <div className="flex flex-wrap items-center justify-between gap-3 border-t border-line pt-4">
              <span className="text-[13px] text-muted">
                {s.pending ? (
                  <>
                    {s.seconds_per_job ? <>About {duration(s.seconds_per_job * waiting)} for {who === 'all' ? 'all' : `the ${number(waiting)} at ${who === 'direct' ? 'direct employers' : 'consultancies'}`}.</> : <>Start small to see how fast your PC is.</>} {dirty && <span className="font-semibold text-warn">Save your changes first.</span>}
                  </>
                ) : (
                  'Everything in your search is read. New jobs are read after the next fetch.'
                )}
              </span>
              <div className="flex gap-2">
                <Button size="sm" variant="secondary" disabled={!waiting || !!s.problem} onClick={() => run(50)}>
                  Read 50
                </Button>
                <Button size="sm" variant="primary" icon={<Play className="size-3.5" />} disabled={!waiting || !!s.problem} loading={starting} onClick={() => run(null)}>
                  Read all {waiting ? number(waiting) : ''}
                </Button>
              </div>
            </div>
          )}
          <div className="border-t border-line pt-4">
            <div className="eyebrow mb-2">Second opinion</div>
            <ReviewPanel />
          </div>
          <MarksCheck marks={s.marks} />
        </div>
      )}
    </Panel>
  )
}

function MarksCheck({ marks }: { marks: MarkAgreement }) {
  const judged = marks.wanted + marks.dismissed
  return (
    <div className="flex flex-col gap-2 border-t border-line pt-4 text-[13px] leading-relaxed text-muted">
      <span className="eyebrow">Does the AI agree with you?</span>
      {!judged ? (
        <span>
          Save, apply to or dismiss jobs as you go. This then shows how often the scores match your choices.
          {marks.unscored > 0 && <span className="text-faint"> ({number(marks.unscored)} marked {marks.unscored === 1 ? 'job has' : 'jobs have'} no current score yet.)</span>}
        </span>
      ) : (
        <>
          <span>
            {marks.agreement !== null ? (
              <>
                It ranks jobs you want above jobs you dismissed <b className="text-ink">{Math.round(marks.agreement * 100)}%</b> of the time (50% would be guessing).{' '}
              </>
            ) : (
              <>Mark at least 3 wanted and 3 dismissed jobs for an overall figure. </>
            )}
            Saved or applied scored 70+: <b className="text-ink">{marks.wanted_good} of {marks.wanted}</b> · dismissed scored 70+:{' '}
            <b className={marks.dismissed_good ? 'text-warn' : 'text-ink'}>{marks.dismissed_good} of {marks.dismissed}</b>
            {marks.unscored > 0 && <span className="text-faint"> · {number(marks.unscored)} marked without a current score</span>}
          </span>
          {marks.misses.length > 0 && (
            <ul className="flex flex-col gap-1">
              {marks.misses.map((miss) => (
                <li key={miss.job_id} className="flex items-center gap-2">
                  <span className="tabular w-7 shrink-0 text-right font-bold text-ink">{miss.score}</span>
                  <span className="w-16 shrink-0 text-xs text-faint capitalize">{miss.mark}</span>
                  <Link to={`/jobs?job=${miss.job_id}`} className="min-w-0 truncate text-text hover:text-accent hover:underline">
                    {miss.title} <span className="text-faint">· {miss.company}</span>
                  </Link>
                </li>
              ))}
            </ul>
          )}
        </>
      )}
    </div>
  )
}

function Mini({ label, value, highlight }: { label: string; value: string; highlight?: boolean }) {
  return (
    <div className="flex flex-col gap-1 border-l border-line pl-3 first:border-l-0 first:pl-0 sm:[&:nth-child(3)]:border-l">
      <span className="eyebrow">{label}</span>
      <span className={cx('tabular font-display text-2xl leading-none font-bold', highlight ? 'text-accent' : 'text-ink')}>{value}</span>
    </div>
  )
}
