import { useEffect, useMemo, useState } from 'react'
import { AlertTriangle, DatabaseZap, ExternalLink, ScanSearch, UserPlus } from 'lucide-react'
import { useBoardFinder, useFollowBoards, useProfile, useStartBoardTask, type FoundBoard, type Task } from '../api'
import { number, plural } from '../format'
import { MultiPicker } from './inputs'
import { boardUrl } from './Discover'
import { Badge, Button, Checkbox, Field, ProgressBar, Segmented, Skeleton, cx, useToast } from '../ui'

const CHECK_BATCH = 500

export function BoardFinderView() {
  const options = useProfile().data
  const home = options?.profile?.preferred_countries ?? []
  const [countries, setCountries] = useState<string[] | null>(null)
  const [minJobs, setMinJobs] = useState(1)
  const chosen = countries ?? home
  const finder = useBoardFinder(chosen, minJobs)
  const start = useStartBoardTask()
  const follow = useFollowBoards()
  const toast = useToast()
  const s = finder.data
  const crawl = s?.tasks.crawl
  const checking = s?.tasks.boardcheck

  const open = useMemo(() => s?.results.filter((r) => !r.followed) ?? [], [s])
  const [picked, setPicked] = useState<Set<string>>(new Set())
  useEffect(() => setPicked(new Set()), [chosen.join(','), minJobs])
  const toggle = (k: string) => setPicked((p) => (p.has(k) ? new Set([...p].filter((x) => x !== k)) : new Set([...p, k])))
  const countryOptions = useMemo(() => (options?.options.countries ?? []).map((c) => ({ value: c.code, label: c.label, prefix: c.flag })), [options])

  const run = (what: { kind: 'collect' } | { kind: 'check'; limit: number }) =>
    start.mutate(what, { onError: (e) => toast(e.message, { tone: 'danger' }) })

  if (!s) return <Skeleton className="h-96" />
  return (
    <div className="flex flex-col gap-8">
      <p className="max-w-3xl text-[15px] leading-relaxed text-muted">
        Common Crawl is a free public archive of the web. Its index lists the job boards companies run on Greenhouse, Lever, Ashby, Teamtailor, Recruitee, SmartRecruiters, Personio, Traffit and BambooHR, so the board is known: no guessing from names. Collect the addresses once, check what each board has open, then follow the ones hiring for IT where you want to work.
      </p>

      <div className="grid gap-px border border-ink bg-ink md:grid-cols-2">
        <Step
          n="01"
          title="Collect board addresses"
          icon={<DatabaseZap className="size-5" />}
          task={crawl}
          done={s.pages > 0 && s.pages_done >= s.pages}
          summary={
            s.boards ? (
              <>
                <b className="text-ink">{number(s.boards)}</b> boards from {number(s.pages_done)} of {number(s.pages)} index pages{s.crawl && <> · {s.crawl}</>}
                <div className="mt-2 flex flex-wrap gap-1.5">
                  {Object.entries(s.by_system)
                    .sort((a, b) => b[1] - a[1])
                    .map(([system, n]) => (
                      <Badge key={system} tone="outline">
                        {system} {number(n)}
                      </Badge>
                    ))}
                </div>
              </>
            ) : (
              'Not collected yet. The index is often overloaded, so this can take a while; progress is kept if it stops.'
            )
          }
          action={
            <Button variant={s.boards ? 'secondary' : 'primary'} icon={<DatabaseZap className="size-4" />} loading={start.isPending} disabled={crawl?.state === 'running'} onClick={() => run({ kind: 'collect' })}>
              {s.boards ? 'Collect the rest' : 'Collect'}
            </Button>
          }
        />
        <Step
          n="02"
          title="Check the boards"
          icon={<ScanSearch className="size-5" />}
          task={checking}
          done={s.boards > 0 && s.to_check === 0}
          summary={
            s.boards ? (
              <>
                <b className="text-ink">{number(s.checked)}</b> checked, {number(s.to_check)} to go · {number(s.with_it_jobs)} have IT jobs open
              </>
            ) : (
              'Reads each board\'s open jobs once through the same public job APIs fetching uses, and notes its IT jobs per country.'
            )
          }
          action={
            <Button variant="primary" icon={<ScanSearch className="size-4" />} disabled={!s.to_check || checking?.state === 'running'} loading={start.isPending} onClick={() => run({ kind: 'check', limit: CHECK_BATCH })}>
              Check {number(Math.min(CHECK_BATCH, s.to_check))}
            </Button>
          }
        />
      </div>

      <section className="border border-line bg-surface">
        <div className="flex flex-wrap items-end gap-4 border-b border-line px-5 py-4">
          <Field label="IT jobs in" className="min-w-64 flex-1">
            <MultiPicker options={countryOptions} value={chosen} onChange={setCountries} placeholder="Any country" />
          </Field>
          <Field label="At least" className="w-56">
            <Segmented options={[{ value: 1, label: '1 job' }, { value: 3, label: '3' }, { value: 10, label: '10' }]} value={minJobs} onChange={setMinJobs} />
          </Field>
          <Button
            variant="solid"
            icon={<UserPlus className="size-4" />}
            disabled={!picked.size}
            loading={follow.isPending}
            onClick={() =>
              follow.mutate([...picked], {
                onSuccess: (r) => {
                  setPicked(new Set())
                  toast(`Following ${plural(r.added, 'more company', 'more companies')}. Fetch to get their jobs.`, { tone: 'ok' })
                },
                onError: (e) => toast(e.message, { tone: 'danger' }),
              })
            }
          >
            Follow {picked.size ? number(picked.size) : ''}
          </Button>
        </div>
        <div className="flex items-center justify-between border-b border-line px-5 py-3 text-[13px] text-muted">
          <span>
            <b className="text-ink">{number(s.matches)}</b> checked boards with IT jobs{chosen.length ? ` in ${chosen.join(', ')}` : ''} · {number(open.length)} not followed
          </span>
          {open.length > 0 && (
            <button type="button" className="font-semibold text-accent hover:underline" onClick={() => setPicked(new Set(open.map((r) => r.key)))}>
              Select all {number(open.length)}
            </button>
          )}
        </div>
        {s.results.length === 0 ? (
          <div className="px-5 py-12 text-center text-sm text-muted">{s.checked ? 'No checked board matches yet. Check more boards, or widen the countries.' : 'Collect and check boards to see results here.'}</div>
        ) : (
          <div className="max-h-[60vh] overflow-auto">
            <table className="w-full min-w-[760px] border-collapse text-sm">
              <thead className="sticky top-0 bg-surface">
                <tr className="border-b border-ink text-left">
                  <th className="w-12 py-3 pl-5" />
                  <th className="eyebrow py-3 pr-4 font-semibold">Company</th>
                  <th className="eyebrow py-3 pr-4 font-semibold">Board</th>
                  <th className="eyebrow py-3 pr-4 text-right font-semibold">{chosen.length ? 'IT here' : 'IT jobs'}</th>
                  <th className="eyebrow py-3 pr-4 text-right font-semibold">All jobs</th>
                  <th className="eyebrow py-3 pr-5 font-semibold">IT jobs by country</th>
                </tr>
              </thead>
              <tbody>
                {s.results.map((r) => (
                  <Row key={r.key} board={r} picked={picked.has(r.key)} onToggle={() => toggle(r.key)} />
                ))}
              </tbody>
            </table>
          </div>
        )}
      </section>
    </div>
  )
}

function Step({ n, title, icon, task, done, summary, action }: { n: string; title: string; icon: React.ReactNode; task: Task | null | undefined; done: boolean; summary: React.ReactNode; action: React.ReactNode }) {
  const running = task?.state === 'running'
  return (
    <div className="flex flex-col gap-4 bg-paper p-6">
      <div className="flex items-center justify-between">
        <span className={cx('font-display text-4xl font-extrabold', done ? 'text-accent' : 'text-line-strong')}>{n}</span>
        <span className="text-ink">{icon}</span>
      </div>
      <h2 className="text-xl font-bold">{title}</h2>
      <div className="text-sm leading-relaxed text-muted">{summary}</div>
      {running ? (
        <div className="flex flex-col gap-2">
          <span className="tabular text-sm font-semibold text-ink">
            {task.total ? `${number(task.done)} / ${number(task.total)}` : 'Starting…'}
          </span>
          <ProgressBar done={task.done} total={task.total} />
          <span className="truncate text-xs text-faint">{task.label}</span>
        </div>
      ) : (
        <div className="flex flex-col items-start gap-3">
          {task?.state === 'error' && (
            <p className="flex gap-2 bg-warn-soft px-3 py-2 text-[13px] text-warn">
              <AlertTriangle className="mt-0.5 size-4 shrink-0" />
              {task.error}
            </p>
          )}
          {action}
        </div>
      )}
    </div>
  )
}

function Row({ board: r, picked, onToggle }: { board: FoundBoard; picked: boolean; onToggle: () => void }) {
  const url = boardUrl(r.provider, r.board_id)
  return (
    <tr className={cx('border-b border-line', r.followed ? 'text-faint' : picked ? 'bg-accent-soft' : 'hover:bg-paper')}>
      <td className="py-2.5 pl-5">{!r.followed && <Checkbox checked={picked} onChange={onToggle} />}</td>
      <td className="max-w-72 truncate py-2.5 pr-4 font-semibold text-ink">
        {r.name}
        {r.followed && <Badge className="ml-2 h-5 text-[11px]">Following</Badge>}
      </td>
      <td className="py-2.5 pr-4">
        {url ? (
          <a href={url} target="_blank" rel="noreferrer" className="inline-flex items-center gap-1.5 font-mono text-xs text-muted hover:text-accent">
            {r.provider}/{r.board_id} <ExternalLink className="size-3" />
          </a>
        ) : (
          <span className="font-mono text-xs text-muted">
            {r.provider}/{r.board_id}
          </span>
        )}
      </td>
      <td className="tabular py-2.5 pr-4 text-right font-display font-bold text-ink">{number(r.in_countries)}</td>
      <td className="tabular py-2.5 pr-4 text-right text-muted">{number(r.jobs)}</td>
      <td className="py-2.5 pr-5 text-xs text-muted">
        {Object.entries(r.countries)
          .map(([code, n]) => `${code} ${n}`)
          .join(' · ') || '—'}
      </td>
    </tr>
  )
}
