import { useEffect, useRef, useSyncExternalStore } from 'react'
import { useQueries, useQueryClient } from '@tanstack/react-query'
import { api, useOverview, type FetchResult, type IndustryResult, type ReviewResult, type ScoreResult, type Task } from '../api'
import { duration, number, plural } from '../format'
import { useToast } from '../ui'
import { getWatched, subscribeWatched, unwatchTask } from '../taskStore'

const unwatch = unwatchTask
const useWatched = () => useSyncExternalStore(subscribeWatched, getWatched)


export function TaskWatcher() {
  const overview = useOverview().data
  const extra = useWatched()
  const client = useQueryClient()
  const toast = useToast()
  const reported = useRef(new Set<string>())

  const running = [overview?.tasks.fetch, overview?.tasks.score, overview?.tasks.review, overview?.tasks.industries].filter((t): t is Task => !!t).map((t) => t.id)
  const ids = [...new Set([...extra, ...running])].filter((id) => !reported.current.has(id))

  const results = useQueries({
    queries: ids.map((id) => ({
      queryKey: ['task', id],
      queryFn: () => api<Task>(`/tasks/${id}`),
      retry: false,
      refetchInterval: (query: { state: { data?: Task; status: string } }) =>
        query.state.status === 'error' || (query.state.data && query.state.data.state !== 'running') ? false : 1000,
    })),
  })

  useEffect(() => {
    results.forEach((result, i) => {
      const id = ids[i]
      if (result.isError) {
        reported.current.add(id)
        unwatch(id)
        return
      }
      const task = result.data
      if (!task || task.state === 'running' || reported.current.has(task.id)) return
      reported.current.add(task.id)
      unwatch(task.id)
      report(task)
      client.invalidateQueries({ predicate: (query) => query.queryKey[0] !== 'task' })
    })
  })

  function report(task: Task) {
    if (task.state === 'error') {
      toast(task.error ?? (task.kind === 'fetch' ? 'Fetching failed' : 'Reading jobs failed'), { tone: 'danger' })
    } else if (task.kind === 'score' && task.result) {
      const r = task.result as ScoreResult
      toast(`Read ${plural(r.scored, 'job')} in ${duration(r.seconds)}` + (r.failed ? ` · ${r.failed} failed` : ''), { tone: r.stopped ? 'neutral' : 'ok' })
    } else if (task.kind === 'review' && task.result) {
      const r = task.result as ReviewResult
      toast(`Reviewed ${plural(r.reviewed, 'top match', 'top matches')}: ${number(r.raised)} raised, ${number(r.lowered)} lowered` + (r.failed ? ` · ${r.failed} failed` : ''), { tone: 'ok' })
    } else if (task.kind === 'industries' && task.result) {
      const r = task.result as IndustryResult
      toast(`Sorted ${plural(r.read, 'company', 'companies')} into industries in ${duration(r.seconds)}` + (r.failed ? ` · ${r.failed} failed` : ''), { tone: r.stopped ? 'neutral' : 'ok' })
    } else if (task.kind === 'fetch' && task.result) {
      const r = task.result as FetchResult
      const warnings = r.warnings.reduce((n, w) => n + w.companies.length, 0)
      toast(`${plural(r.new, 'new job')} · ${number(r.updated)} changed · ${number(r.closed)} closed` + (warnings ? ` · ${plural(warnings, 'warning')}` : ''), { tone: 'ok' })
    }
  }

  return null
}
