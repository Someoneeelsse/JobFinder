import { useCallback, useEffect, useMemo, useRef, useState } from 'react'
import { useNavigate } from 'react-router'
import { FileSearch, Inbox, Sparkles } from 'lucide-react'
import { useJob, useJobs, useMarkJob, useOverview, usePrefetchJob, type JobSummary, type Mark } from '../api'
import { number } from '../format'
import { FilterBar } from '../components/Filters'
import { JobCard } from '../components/JobCard'
import { JobDetailPanel } from '../components/JobDetail'
import { Button, Drawer, Empty, Skeleton, Spinner, cx, useToast } from '../ui'
import { useJobFilters } from './useJobFilters'

function useWide() {
  const query = '(min-width: 1100px)'
  const [wide, setWide] = useState(() => window.matchMedia(query).matches)
  useEffect(() => {
    const media = window.matchMedia(query)
    const onChange = () => setWide(media.matches)
    media.addEventListener('change', onChange)
    return () => media.removeEventListener('change', onChange)
  }, [])
  return wide
}

export function JobsPage() {
  const overview = useOverview().data
  const hasProfile = overview?.scoring.has_profile ?? false
  const { filters, update, clear, active, selected, select } = useJobFilters(hasProfile || !overview ? 'match' : 'newest')
  const jobs = useJobs(filters)
  const mark = useMarkJob()
  const prefetch = usePrefetchJob()
  const toast = useToast()
  const wide = useWide()
  const navigate = useNavigate()

  const items = useMemo(() => jobs.data?.pages.flatMap((page) => page.items) ?? [], [jobs.data])
  const total = jobs.data?.pages[0]?.total ?? 0
  const index = items.findIndex((job) => job.id === selected)
  const linked = useJob(index < 0 ? selected : null).data
  const current = index >= 0 ? items[index] : (linked ?? null)

  useEffect(() => {
    if (wide && selected === null && items.length && !jobs.isPlaceholderData) select(items[0].id)
  }, [wide, selected, items, select, jobs.isPlaceholderData])

  useEffect(() => {
    if (index >= 0) [items[index + 1], items[index - 1]].forEach((job) => job && prefetch(job.id))
  }, [index, items, prefetch])

  const move = useCallback(
    (step: number) => {
      if (!items.length) return
      const next = items[Math.max(0, Math.min(items.length - 1, (index < 0 ? -1 : index) + step))]
      select(next.id)
      document.getElementById(`job-${next.id}`)?.scrollIntoView({ block: 'nearest' })
      if (index + step >= items.length - 5 && jobs.hasNextPage && !jobs.isFetchingNextPage) jobs.fetchNextPage()
    },
    [items, index, select, jobs],
  )

  const setMark = useCallback(
    (job: JobSummary, status: Mark) => {
      const next = job.mark === status ? null : status
      const previous = job.mark
      mark.mutate({ id: job.id, status: next }, { onError: (e) => toast(e.message, { tone: 'danger' }) })
      if (next === 'dismissed') {
        const following = items[index + 1] ?? items[index - 1]
        if (following && job.id === selected) select(following.id)
        toast(`Dismissed “${job.title}”`, { action: { label: 'Undo', run: () => mark.mutate({ id: job.id, status: previous }) } })
      } else if (next === 'saved') toast('Saved to your shortlist', { tone: 'ok' })
      else if (next === 'applied') toast('Marked as applied', { tone: 'ok' })
    },
    [mark, items, index, selected, select, toast],
  )

  useEffect(() => {
    const onKey = (e: KeyboardEvent) => {
      const target = e.target
      const typing = target instanceof HTMLElement && target.closest('input, textarea, select, [contenteditable]')
      if (e.metaKey || e.ctrlKey || e.altKey || typing || document.querySelector('[role="dialog"], aside.animate-slide-in')) return
      const key = e.key.toLowerCase()
      if (key === 'j' || key === 'arrowdown') move(1)
      else if (key === 'k' || key === 'arrowup') move(-1)
      else if (current && key === 's') setMark(current, 'saved')
      else if (current && key === 'a') setMark(current, 'applied')
      else if (current && key === 'd') setMark(current, 'dismissed')
      else if (current && key === 'o') window.open(current.apply_url ?? current.url, '_blank', 'noreferrer')
      else return
      e.preventDefault()
    }
    window.addEventListener('keydown', onKey)
    return () => window.removeEventListener('keydown', onKey)
  }, [move, current, setMark])

  return (
    <div className="flex h-full flex-col">
      <FilterBar
        filters={filters}
        update={update}
        clear={clear}
        active={active}
        hasProfile={hasProfile}
        right={
          !hasProfile && (
            <Button variant="primary" icon={<Sparkles className="size-4" />} onClick={() => navigate('/profile')}>
              Set up AI matching
            </Button>
          )
        }
      />

      <div className="flex min-h-0 flex-1">
        <section className={cx('flex min-w-0 flex-col', wide ? 'w-[44%] max-w-[620px] shrink-0 border-r border-line' : 'flex-1')}>
          <div className="flex h-16 shrink-0 items-center justify-between gap-3 border-b border-line px-5">
            <div className="flex items-baseline gap-2">
              <span className="tabular font-display text-[28px] leading-none font-extrabold tracking-tight text-ink">{number(total)}</span>
              <span className="text-sm text-muted">{total === 1 ? 'job' : 'jobs'}</span>
              {jobs.isFetching && !jobs.isFetchingNextPage && <Spinner className="size-3.5 self-center" />}
            </div>

          </div>
          <div className="min-h-0 flex-1 overflow-y-auto">
            {jobs.isPending ? (
              <ListSkeleton />
            ) : jobs.isError ? (
              <Empty icon={<FileSearch className="size-5" />} title="Couldn't load jobs">
                {jobs.error.message}
              </Empty>
            ) : !items.length ? (
              <Empty
                icon={<Inbox className="size-5" />}
                title={active ? 'No jobs match these filters' : 'No jobs yet'}
                action={active ? <Button size="sm" variant="solid" onClick={clear}>Clear filters</Button> : undefined}
              >
                {active ? 'Try removing a filter or two.' : 'Add companies, then fetch their jobs from the top bar.'}
              </Empty>
            ) : (
              <ul className={cx('divide-y divide-line transition-opacity', jobs.isFetching && !jobs.isFetchingNextPage && 'opacity-60')}>
                {items.map((job) => (
                  <li key={job.id} id={`job-${job.id}`}>
                    <JobCard job={job} selected={job.id === selected} onSelect={() => select(job.id)} onHover={() => prefetch(job.id)} />
                  </li>
                ))}
                <InfiniteSentinel onVisible={() => jobs.hasNextPage && !jobs.isFetchingNextPage && jobs.fetchNextPage()} />
                {jobs.isFetchingNextPage && (
                  <li className="flex justify-center py-5">
                    <Spinner />
                  </li>
                )}
                {!jobs.hasNextPage && items.length > 10 && <li className="py-8 text-center text-xs text-faint">That's all {number(total)}.</li>}
              </ul>
            )}
          </div>
        </section>

        {wide ? (
          <section className="min-w-0 flex-1 overflow-y-auto bg-surface">{current ? <JobDetailPanel summary={current} onMark={setMark} /> : null}</section>
        ) : (
          <Drawer open={!!current} onClose={() => select(null)} title={current?.company ?? ''} width="w-[720px]">
            {current && <JobDetailPanel summary={current} onMark={setMark} />}
          </Drawer>
        )}
      </div>
    </div>
  )
}

function InfiniteSentinel({ onVisible }: { onVisible: () => void }) {
  const ref = useRef<HTMLLIElement>(null)
  const callback = useRef(onVisible)
  callback.current = onVisible
  useEffect(() => {
    const element = ref.current
    if (!element) return
    const observer = new IntersectionObserver(([entry]) => entry.isIntersecting && callback.current(), { rootMargin: '400px' })
    observer.observe(element)
    return () => observer.disconnect()
  }, [])
  return <li ref={ref} aria-hidden className="h-px" />
}

function ListSkeleton() {
  return (
    <div className="divide-y divide-line">
      {Array.from({ length: 7 }, (_, i) => (
        <div key={i} className="flex gap-4 px-5 py-4">
          <Skeleton className="size-12" />
          <div className="flex-1 space-y-2">
            <Skeleton className="h-4 w-3/4" />
            <Skeleton className="h-3 w-1/2" />
            <Skeleton className="h-6 w-2/3" />
          </div>
        </div>
      ))}
    </div>
  )
}
