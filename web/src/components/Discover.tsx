import { useEffect, useMemo, useState } from 'react'
import { useQueryClient } from '@tanstack/react-query'
import { ExternalLink, Radar, UserPlus } from 'lucide-react'
import { useDiscovery, useFollowDiscovered, useStartDiscovery, useTask, type DiscoveredEmployer } from '../api'
import { number, plural } from '../format'
import { Badge, Button, Checkbox, Empty, ProgressBar, Skeleton, Stat, cx, useToast } from '../ui'

const BATCH = 200

export function boardUrl(provider: string, id: string): string | null {
  const urls: Record<string, string> = {
    greenhouse: `https://job-boards.greenhouse.io/${id}`,
    lever: id.startsWith('eu/') ? `https://jobs.eu.lever.co/${id.slice(3)}` : `https://jobs.lever.co/${id}`,
    ashby: `https://jobs.ashbyhq.com/${id}`,
    teamtailor: `https://${id}.teamtailor.com/jobs`,
    recruitee: `https://${id}.recruitee.com`,
    smartrecruiters: `https://jobs.smartrecruiters.com/${id}`,
    traffit: `https://${id}.traffit.com/career`,
    bamboohr: `https://${id}.bamboohr.com/careers`,
    personio: `https://${id}.jobs.personio.de`,
    workable: `https://apply.workable.com/${id}`,
  }
  return urls[provider] ?? null
}

export function DiscoverView({ onAddBoard }: { onAddBoard: () => void }) {
  const state = useDiscovery()
  const start = useStartDiscovery()
  const follow = useFollowDiscovered()
  const client = useQueryClient()
  const toast = useToast()
  const [taskId, setTaskId] = useState<string | null>(null)
  const d = state.data
  const running = d?.task?.state === 'running' ? d.task : null
  const task = useTask<{ checked: number; found: number; confirmed: number }>(taskId ?? running?.id ?? null, (t) => {
    setTaskId(null)
    client.invalidateQueries({ queryKey: ['discovery'] })
    if (t.state === 'done' && t.result) toast(`Checked ${number(t.result.checked)}: found ${number(t.result.found)}, ${number(t.result.confirmed)} confirmed`, { tone: 'ok' })
    else if (t.state === 'error') toast(t.error ?? 'Discovery failed', { tone: 'danger' })
  }).data
  const active = task && task.state === 'running' ? task : null

  const open = useMemo(() => d?.found.filter((f) => !f.followed) ?? [], [d])
  const [picked, setPicked] = useState<Set<string>>(new Set())
  useEffect(() => setPicked(new Set(open.filter((f) => f.confirmed).map((f) => f.name))), [open])

  if (state.isPending) return <Skeleton className="h-96" />
  if (!d) return null
  if (!d.boards.length || !d.employers) {
    return (
      <Empty icon={<Radar className="size-5" />} title="Follow a job board first" action={<Button variant="solid" onClick={onAddBoard}>Add companies</Button>}>
        Discovery starts from the employers listed on a job board. Add <b className="text-ink">JustJoin.it</b> under Add companies → From the catalog, fetch its jobs, then come back.
      </Empty>
    )
  }

  const toggle = (name: string) => setPicked((s) => (s.has(name) ? new Set([...s].filter((n) => n !== name)) : new Set([...s, name])))
  const run = () =>
    start.mutate(BATCH, {
      onSuccess: (t) => setTaskId(t.id),
      onError: (e) => toast(e.message, { tone: 'danger' }),
    })
  const followPicked = () =>
    follow.mutate([...picked], {
      onSuccess: (r) => toast(`Following ${plural(r.added, 'more company', 'more companies')}. Fetch to get their jobs.`, { tone: 'ok' }),
      onError: (e) => toast(e.message, { tone: 'danger' }),
    })

  return (
    <div className="flex flex-col gap-8">
      <p className="max-w-3xl text-[15px] leading-relaxed text-muted">
        Every employer on <span className="font-semibold text-ink">{d.boards.join(', ')}</span> is a lead. Discovery looks up each one's own job system (Greenhouse, Lever, Ashby, Teamtailor, Recruitee…) by name. Following it directly gives direct apply links, full descriptions and the jobs it has in other countries too. A match is <i>confirmed</i> when the job system names the same employer; check the others before following.
      </p>

      <div className="grid grid-cols-2 gap-y-5 border-y border-line py-5 sm:grid-cols-4">
        <Stat label="Employers on boards" value={number(d.employers)} />
        <Stat label="Still to check" value={number(d.to_check)} accent={d.to_check > 0} />
        <Stat label="Checked" value={number(d.checked)} sub={`${number(d.not_found)} without a job system we read`} />
        <Stat label="Found, not followed" value={number(open.length)} sub={`${number(open.filter((f) => f.confirmed).length)} confirmed`} />
      </div>

      {active ? (
        <section className="bg-ink px-6 py-5 text-paper">
          <div className="flex items-baseline justify-between gap-4">
            <span className="font-display text-xl font-bold">
              Checking employers <span className="tabular text-paper/60">{number(active.done)} / {number(active.total)}</span>
            </span>
          </div>
          <ProgressBar done={active.done} total={active.total} className="mt-3 bg-paper/15" />
          <div className="mt-2 truncate text-sm text-paper/60">{active.label}</div>
        </section>
      ) : (
        d.to_check > 0 && (
          <div className="flex flex-wrap items-center justify-between gap-4 border border-ink bg-surface px-6 py-5">
            <div>
              <div className="font-display text-xl font-bold text-ink">Check the next {number(Math.min(BATCH, d.to_check))} employers</div>
              <p className="text-sm text-muted">Most jobs first. A few seconds per employer; you can keep browsing.</p>
            </div>
            <Button variant="primary" size="lg" icon={<Radar className="size-4" />} loading={start.isPending} onClick={run}>
              Start checking
            </Button>
          </div>
        )
      )}

      {d.found.length > 0 && (
        <section className="border border-line bg-surface">
          <div className="flex flex-wrap items-center justify-between gap-3 border-b border-line px-5 py-4">
            <h2 className="text-xl font-bold">Found job systems</h2>
            <Button variant="solid" icon={<UserPlus className="size-4" />} disabled={!picked.size} loading={follow.isPending} onClick={followPicked}>
              Follow {picked.size ? number(picked.size) : ''}
            </Button>
          </div>
          <div className="overflow-x-auto">
            <table className="w-full min-w-[720px] border-collapse text-sm">
              <thead>
                <tr className="border-b border-ink text-left">
                  <th className="w-12 py-3 pl-5" />
                  <th className="eyebrow py-3 pr-4 font-semibold">Employer</th>
                  <th className="eyebrow py-3 pr-4 text-right font-semibold">On boards</th>
                  <th className="eyebrow py-3 pr-4 font-semibold">Own job system</th>
                  <th className="eyebrow py-3 pr-4 text-right font-semibold">Open jobs</th>
                  <th className="eyebrow py-3 pr-5 font-semibold">Match</th>
                </tr>
              </thead>
              <tbody>
                {d.found.map((f) => (
                  <Row key={f.name} found={f} picked={picked.has(f.name)} onToggle={() => toggle(f.name)} />
                ))}
              </tbody>
            </table>
          </div>
        </section>
      )}
    </div>
  )
}

function Row({ found: f, picked, onToggle }: { found: DiscoveredEmployer; picked: boolean; onToggle: () => void }) {
  const url = boardUrl(f.provider, f.board_id)
  return (
    <tr className={cx('border-b border-line', f.followed ? 'text-faint' : picked ? 'bg-accent-soft' : 'hover:bg-paper')}>
      <td className="py-2.5 pl-5">{!f.followed && <Checkbox checked={picked} onChange={onToggle} />}</td>
      <td className="py-2.5 pr-4 font-semibold text-ink">{f.name}</td>
      <td className="tabular py-2.5 pr-4 text-right">{number(f.board_jobs)}</td>
      <td className="py-2.5 pr-4">
        {url ? (
          <a href={url} target="_blank" rel="noreferrer" className="inline-flex items-center gap-1.5 font-mono text-xs text-muted hover:text-accent">
            {f.provider}/{f.board_id} <ExternalLink className="size-3" />
          </a>
        ) : (
          <span className="font-mono text-xs text-muted">
            {f.provider}/{f.board_id}
          </span>
        )}
      </td>
      <td className="tabular py-2.5 pr-4 text-right font-display font-bold text-ink">{number(f.open_jobs)}</td>
      <td className="py-2.5 pr-5">
        {f.followed ? <Badge>Following</Badge> : f.confirmed ? <Badge tone="ok">Confirmed</Badge> : <Badge tone="warning">Check it</Badge>}
      </td>
    </tr>
  )
}
