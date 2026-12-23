import { useCallback, useMemo } from 'react'
import { useSearchParams } from 'react-router'
import type { JobFilters } from '../api'

const list = (value: string | null) => (value ? value.split(',').filter(Boolean) : [])

export function useJobFilters(defaultSort: string) {
  const [params, setParams] = useSearchParams()
  const filters: JobFilters = useMemo(
    () => ({
      text: params.get('q') ?? '',
      countries: list(params.get('countries')),
      fields: list(params.get('fields')),
      employers: list(params.get('employers')),
      contracts: list(params.get('contracts')),
      industries: list(params.get('industries')),
      companies: list(params.get('companies')).map(Number).filter(Number.isFinite),
      remote: params.get('remote') === '1',
      pays: params.get('pays') === '1',
      posted: Number(params.get('posted') ?? 0),
      minScore: Number(params.get('min') ?? 0),
      status: params.get('status') ?? 'all',
      sort: params.get('sort') ?? defaultSort,
    }),
    [params, defaultSort],
  )
  const selected = params.get('job') ? Number(params.get('job')) : null

  const update = useCallback(
    (changes: Partial<JobFilters>) => {
      setParams(
        (current) => {
          const next = new URLSearchParams(current)
          const set = (key: string, value: string | null) => (value ? next.set(key, value) : next.delete(key))
          if ('text' in changes) set('q', changes.text || null)
          if ('countries' in changes) set('countries', changes.countries!.join(',') || null)
          if ('fields' in changes) set('fields', changes.fields!.join(',') || null)
          if ('employers' in changes) set('employers', changes.employers!.join(',') || null)
          if ('contracts' in changes) set('contracts', changes.contracts!.join(',') || null)
          if ('industries' in changes) set('industries', changes.industries!.join(',') || null)
          if ('companies' in changes) set('companies', changes.companies!.join(',') || null)
          if ('remote' in changes) set('remote', changes.remote ? '1' : null)
          if ('pays' in changes) set('pays', changes.pays ? '1' : null)
          if ('posted' in changes) set('posted', changes.posted ? String(changes.posted) : null)
          if ('minScore' in changes) set('min', changes.minScore ? String(changes.minScore) : null)
          if ('status' in changes) set('status', changes.status && changes.status !== 'all' ? changes.status : null)
          if ('sort' in changes) set('sort', changes.sort && changes.sort !== defaultSort ? changes.sort : null)
          next.delete('job')
          return next
        },
        { replace: true },
      )
    },
    [setParams, defaultSort],
  )

  const select = useCallback(
    (id: number | null) =>
      setParams(
        (current) => {
          const next = new URLSearchParams(current)
          if (id === null) next.delete('job')
          else next.set('job', String(id))
          return next
        },
        { replace: true },
      ),
    [setParams],
  )

  const clear = useCallback(() => setParams(new URLSearchParams(), { replace: true }), [setParams])

  const active =
    !!filters.text || filters.countries.length + filters.fields.length + filters.companies.length + filters.contracts.length + filters.industries.length > 0 || filters.remote || filters.pays || !!filters.posted || !!filters.minScore || filters.status !== 'all'

  return { filters, update, clear, active, selected, select }
}
